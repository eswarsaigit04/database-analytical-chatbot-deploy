"""
semantic_cache.py
=================
Semantic query cache.

Architecture (revised)
----------------------
ChromaDB  — stores ONLY query text embeddings + a `message_id` pointer.
PostgreSQL — remains the single source of truth; the full result
             (answer, sql, data JSONB, charts JSONB) is fetched from
             chat_messages using the stored message_id on a cache hit.

This avoids duplicating large result payloads into ChromaDB metadata.

Flow
----
  store(query, message_id, org_id, db_id)
      ↳ embed query → upsert into ChromaDB with metadata={message_id, ...}

  lookup(query, org_id, db_id) → dict | None
      ↳ embed query → find nearest ChromaDB match (cosine ≤ threshold)
      ↳ read message_id from ChromaDB metadata
      ↳ SELECT from chat_messages WHERE message_id = <id>
      ↳ return row as result dict

Configuration (via .env)
------------------------
  CACHE_ENABLED              = true   # master on/off switch
  CACHE_SIMILARITY_THRESHOLD = 0.30   # cosine distance (lower = stricter)
  CACHE_TTL_HOURS            = 24     # hours before an entry is considered stale
"""

import os
import traceback
from datetime import datetime, timedelta, timezone
from typing import Optional

import chromadb
from chromadb.utils import embedding_functions

from utils.logger import logger


# ---------------------------------------------------------------------------
# ChromaDB collection names
# ---------------------------------------------------------------------------
COLLECTION_NAME  = "semantic_query_cache"
STATS_COLLECTION = "semantic_cache_stats"


# ---------------------------------------------------------------------------
# Env helpers
# ---------------------------------------------------------------------------

def _env_bool(key: str, default: bool) -> bool:
    val = os.getenv(key, "").strip().lower()
    if val in ("1", "true", "yes", "on"):
        return True
    if val in ("0", "false", "no", "off"):
        return False
    return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except ValueError:
        return default


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default


# ---------------------------------------------------------------------------
# SemanticCache
# ---------------------------------------------------------------------------

class SemanticCache:
    """
    Semantic cache that indexes query text in ChromaDB and fetches full
    results from PostgreSQL (chat_messages) on a cache hit.

    Usage in Orchestrator
    ---------------------
        # ① Lookup before running the pipeline
        cached = self.cache.lookup(query, org_id, db_id)
        if cached:
            return {**cached, "cache_hit": True}

        # ② Run the full pipeline …
        result = self._run_pipeline(...)

        # ③ After app.py persists the assistant message, store the pointer
        #    (called from main.py after cs_add_message returns message_id)
        self.cache.store(query, message_id, org_id, db_id)
    """

    def __init__(self, db_path: str = None):
        self.enabled   = _env_bool("CACHE_ENABLED", True)
        self.threshold = _env_float("CACHE_SIMILARITY_THRESHOLD", 0.30)
        self.ttl_hours = _env_int("CACHE_TTL_HOURS", 24)

        if not self.enabled:
            logger.info("SemanticCache: disabled via CACHE_ENABLED=false")
            return

        if db_path is None:
            db_path = os.getenv("CHROMA_DB_PATH", "./chroma_db")

        try:
            self.client   = chromadb.PersistentClient(path=db_path)
            self.embed_fn = embedding_functions.DefaultEmbeddingFunction()

            self.collection = self.client.get_or_create_collection(
                name=COLLECTION_NAME,
                embedding_function=self.embed_fn,
                metadata={"hnsw:space": "cosine"},
            )
            self.stats_col = self.client.get_or_create_collection(
                name=STATS_COLLECTION,
                embedding_function=self.embed_fn,
            )
            logger.info(
                f"SemanticCache: Initialised | threshold={self.threshold} | "
                f"ttl={self.ttl_hours}h | db='{db_path}'"
            )
        except Exception as e:
            logger.error(f"SemanticCache: Initialisation failed — {e}")
            self.enabled = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def lookup(self, query: str, org_id: str, db_id: str) -> Optional[dict]:
        """
        Search ChromaDB for a semantically similar cached query.

        On a hit:
          1. Read the stored message_id from ChromaDB metadata.
          2. Fetch the full assistant message row from PostgreSQL.
          3. Return it as a result dict ready for the API response.

        Returns None on a miss or any error (graceful degradation).
        """
        if not self.enabled:
            return None
        try:
            if self.collection.count() == 0:
                return None

            results = self.collection.query(
                query_texts=[query],
                n_results=1,
                where=self._scope_filter(org_id, db_id),
                include=["distances", "metadatas"],
            )

            if not results or not results.get("distances"):
                return None

            distance  = results["distances"][0][0]
            metadata  = results["metadatas"][0][0]
            cached_at = metadata.get("cached_at", "")

            logger.info(
                f"SemanticCache: Nearest distance={distance:.4f} "
                f"(threshold={self.threshold}) | org={org_id} | db={db_id}"
            )

            # --- Similarity threshold check ---
            if distance > self.threshold:
                self._record_miss(org_id, db_id)
                logger.info("SemanticCache: MISS — distance exceeds threshold")
                return None

            # --- TTL check ---
            if cached_at and not self._is_fresh(cached_at):
                self._record_miss(org_id, db_id)
                logger.info(
                    f"SemanticCache: MISS — entry expired "
                    f"(cached_at={cached_at}, ttl={self.ttl_hours}h)"
                )
                return None

            # --- Fetch full result from PostgreSQL using message_id ---
            message_id = metadata.get("message_id")
            if not message_id:
                logger.warning("SemanticCache: HIT but no message_id stored — treating as miss")
                return None

            result = self._fetch_from_postgres(message_id, org_id)
            if result is None:
                # Message may have been deleted; treat as miss
                self._record_miss(org_id, db_id)
                return None

            self._record_hit(org_id, db_id)
            logger.info(
                f"SemanticCache: HIT | distance={distance:.4f} | "
                f"message_id={message_id} | query='{query[:60]}'"
            )
            return result

        except Exception as e:
            logger.error(f"SemanticCache.lookup error — {e}")
            logger.debug(traceback.format_exc())
            return None

    def store(self, query: str, message_id: str, org_id: str, db_id: str,
              query_type: str = "") -> None:
        """
        Index a query → message_id mapping in ChromaDB.

        Only the query text + message_id are stored here.
        The full result lives in PostgreSQL (chat_messages).

        Args:
            query:      The original user query text.
            message_id: UUID of the assistant chat_messages row that holds
                        the full result (answer, sql, data, charts).
            org_id:     Organisation scope.
            db_id:      Database scope.
            query_type: e.g. "SIMPLE_QA", "ANALYSIS" (stored for stats only).
        """
        if not self.enabled:
            return
        try:
            # Don't index greet/error responses
            if query_type in ("ERROR", "GREET", "NO_SCHEMA"):
                return

            cache_id  = self._make_id(query, org_id, db_id)
            cached_at = datetime.now(timezone.utc).isoformat()

            self.collection.upsert(
                ids=[cache_id],
                documents=[query],
                metadatas=[{
                    "org_id":     org_id,
                    "db_id":      db_id,
                    "query":      query[:500],
                    "query_type": query_type,
                    "message_id": message_id,
                    "cached_at":  cached_at,
                }],
            )
            logger.info(
                f"SemanticCache: Indexed | message_id={message_id} | "
                f"type={query_type} | query='{query[:60]}'"
            )
        except Exception as e:
            logger.error(f"SemanticCache.store error — {e}")
            logger.debug(traceback.format_exc())

    def invalidate(self, org_id: str, db_id: str) -> int:
        """
        Delete all ChromaDB cache index entries for an org+db.
        PostgreSQL data is NOT touched (it lives in chat_messages).

        Returns the number of entries removed.
        """
        if not self.enabled:
            return 0
        try:
            where    = self._scope_filter(org_id, db_id)
            existing = self.collection.get(where=where)
            ids      = existing.get("ids", [])
            if ids:
                self.collection.delete(ids=ids)
                logger.info(
                    f"SemanticCache: Invalidated {len(ids)} index entries "
                    f"for org={org_id} | db={db_id}"
                )
            return len(ids)
        except Exception as e:
            logger.error(f"SemanticCache.invalidate error — {e}")
            return 0

    def get_stats(self, org_id: str, db_id: str) -> dict:
        """Return hit/miss statistics for an org+db."""
        if not self.enabled:
            return {"enabled": False}
        try:
            stats_id = f"stats__{org_id}__{db_id}"
            res = self.stats_col.get(ids=[stats_id])
            hits   = 0
            misses = 0
            if res and res.get("metadatas") and res["metadatas"][0]:
                meta   = res["metadatas"][0]
                hits   = int(meta.get("hits",   0))
                misses = int(meta.get("misses", 0))

            cache_count = 0
            try:
                entries = self.collection.get(where=self._scope_filter(org_id, db_id))
                cache_count = len(entries.get("ids", []))
            except Exception:
                pass

            total = hits + misses
            return {
                "enabled":        True,
                "threshold":      self.threshold,
                "ttl_hours":      self.ttl_hours,
                "hits":           hits,
                "misses":         misses,
                "total_queries":  total,
                "hit_rate":       round(hits / total, 3) if total > 0 else 0.0,
                "cached_entries": cache_count,
            }
        except Exception as e:
            logger.error(f"SemanticCache.get_stats error — {e}")
            return {"enabled": True, "error": str(e)}

    # ------------------------------------------------------------------
    # PostgreSQL fetch
    # ------------------------------------------------------------------

    def _fetch_from_postgres(self, message_id: str, org_id: str) -> Optional[dict]:
        """
        Fetch the assistant message from chat_messages by primary key.

        Returns a result dict shaped like the Orchestrator's normal output,
        or None if the row is not found.
        """
        try:
            from storage.schema_manager import get_db_connection, release_db_connection
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT m.content,
                           m.sql,
                           m.query_type,
                           m.understanding,
                           m.data,
                           m.charts,
                           m.is_error,
                           m.steps,
                           m.duration
                    FROM chat_messages m
                    JOIN chat_conversations c
                      ON c.conversation_id = m.conversation_id
                    WHERE m.message_id = %s
                      AND m.role = 'assistant'
                      AND c.org_id = %s
                    """,
                    (message_id, org_id),
                )
                row = cur.fetchone()
                cur.close()
            finally:
                release_db_connection(conn)

            if not row:
                logger.warning(
                    f"SemanticCache: message_id={message_id} not found in "
                    f"chat_messages for org={org_id}"
                )
                return None

            content, sql, query_type, understanding, data, charts, is_error, steps, duration = row

            if is_error:
                # Don't serve cached error messages
                return None

            return {
                "answer":         content or "",
                "sql":            sql,
                "query_type":     query_type or "",
                "understanding":  understanding or {},
                "data":           data or [],
                "visualizations": charts or [],
                "steps":          steps,
                "duration":       float(duration) if duration is not None else None,
            }

        except Exception as e:
            logger.error(f"SemanticCache._fetch_from_postgres error — {e}")
            logger.debug(traceback.format_exc())
            return None

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _scope_filter(self, org_id: str, db_id: str) -> dict:
        return {
            "$and": [
                {"org_id": {"$eq": org_id}},
                {"db_id":  {"$eq": db_id}},
            ]
        }

    def _make_id(self, query: str, org_id: str, db_id: str) -> str:
        import hashlib
        key = f"{org_id}__{db_id}__{query.strip().lower()}"
        return "cache__" + hashlib.sha256(key.encode()).hexdigest()[:40]

    def _is_fresh(self, cached_at: str) -> bool:
        try:
            ts = datetime.fromisoformat(cached_at)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            cutoff = datetime.now(timezone.utc) - timedelta(hours=self.ttl_hours)
            return ts >= cutoff
        except Exception:
            return False

    def _record_hit(self, org_id: str, db_id: str) -> None:
        self._increment_stat(org_id, db_id, "hits")

    def _record_miss(self, org_id: str, db_id: str) -> None:
        self._increment_stat(org_id, db_id, "misses")

    def _increment_stat(self, org_id: str, db_id: str, field: str) -> None:
        try:
            stats_id = f"stats__{org_id}__{db_id}"
            res = self.stats_col.get(ids=[stats_id])
            if res and res.get("metadatas") and res["metadatas"][0]:
                meta = dict(res["metadatas"][0])
                meta[field] = int(meta.get(field, 0)) + 1
            else:
                meta = {"org_id": org_id, "db_id": db_id, "hits": 0, "misses": 0}
                meta[field] = 1
            self.stats_col.upsert(
                ids=[stats_id],
                documents=[f"stats for {org_id}/{db_id}"],
                metadatas=[meta],
            )
        except Exception as e:
            logger.warning(f"SemanticCache: stat update failed — {e}")
