"""
pipeline/metadata_pipeline.py
==============================
Orchestrates the full 5-step metadata pipeline for a user-registered database.

Pipeline steps:
  1. Schema extraction   (SchemaExtractor)
  2. LLM descriptions    (description_generator.generate_descriptions)
  3. Vector indexing     (VectorStore.index_schemas)
  4. Registry status update (DBRegistry.update_sync_status)

Also provides smart_sync() — diffing live schema vs. indexed schema
and re-indexing only the tables that changed or were added.

Runs in a background thread so API calls return immediately.
"""

import traceback
from typing import Dict, List
from datetime import datetime

from utils.logger import logger
from pipeline.db_registry import DBRegistry
from pipeline.extractor import SchemaExtractor
from pipeline.description_generator import generate_descriptions
from pipeline.discovery import fetch_tables_in_schema
from services.vector_store import VectorStore


# ---------------------------------------------------------------------------
# In-memory sync status store — keyed by db_id
# ---------------------------------------------------------------------------

_sync_status: Dict[str, Dict] = {}


def get_sync_status(db_id: str) -> Dict:
    """
    Returns the current pipeline status for a db_id.

    First checks the in-memory `_sync_status` map (which has step-level detail
    for active syncs). Falls back to the persisted `status` column in
    `registered_databases` so the UI still gets a meaningful answer after a
    server restart.
    """
    if db_id in _sync_status:
        return _sync_status[db_id]

    if db_id.startswith("local-"):
        return {
            "db_id": db_id,
            "status": "unknown",
            "step": None,
            "message": "Local storage sync status unknown in memory.",
            "started_at": None,
            "finished_at": None,
            "error": None,
        }

    try:
        cfg = DBRegistry().get_db_config(db_id)
        if cfg and cfg.get("status"):
            return {
                "db_id":       db_id,
                "status":      cfg["status"],
                "step":        "complete" if cfg["status"] == "synced" else cfg["status"],
                "message":     f"Persisted status: {cfg['status']}",
                "started_at":  None,
                "finished_at": str(cfg.get("last_synced_at")) if cfg.get("last_synced_at") else None,
                "error":       None,
            }
    except Exception as e:
        logger.warning(f"get_sync_status fallback failed for db_id='{db_id}' — {e}")

    return {
        "db_id": db_id,
        "status": "unknown",
        "step": None,
        "message": "No sync has been started for this database.",
        "started_at": None,
        "finished_at": None,
        "error": None,
    }


def _update_status(db_id: str, status: str, step: str, message: str = "") -> None:
    _sync_status[db_id] = {
        "db_id":       db_id,
        "status":      status,
        "step":        step,
        "message":     message,
        "started_at":  _sync_status.get(db_id, {}).get("started_at"),
        "finished_at": None,
        "error":       None,
    }
    logger.info(f"MetadataPipeline [{db_id}]: [{status}] {step} — {message}")


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

class MetadataPipeline:
    """
    Runs the full metadata pipeline or smart sync for a registered database.
    Designed to be called in a background thread.
    """

    def __init__(self):
        self.registry     = DBRegistry()
        self.vector_store = VectorStore()

    # -----------------------------------------------------------------------
    # Full pipeline
    # -----------------------------------------------------------------------

    def run(
        self,
        db_id: str,
        org_id: str,
        db_type: str,
        schema_name: str,
    ) -> None:
        """
        Full pipeline: Extract → Describe → Index → Mark synced.

        Args:
            db_id:       Registered database identifier.
            org_id:      Organization identifier.
            db_type:     "postgresql" | "mysql" | "sqlite"
            schema_name: The schema/namespace to extract.
        """
        _sync_status[db_id] = {
            "db_id":       db_id,
            "status":      "syncing",
            "step":        "starting",
            "message":     "Pipeline starting...",
            "started_at":  datetime.utcnow().isoformat(),
            "finished_at": None,
            "error":       None,
        }

        try:
            # ------------------------------------------------------------------
            # Step 1: Schema extraction
            # ------------------------------------------------------------------
            _update_status(db_id, "syncing", "extracting_schema",
                           f"Extracting schema from '{schema_name}'...")
            self.registry.update_sync_status(db_id, "syncing")

            extractor = SchemaExtractor(db_id=db_id, db_type=db_type, org_id=org_id)
            raw_tables = extractor.extract_full_metadata(schema_name=schema_name)

            if not raw_tables:
                raise ValueError(
                    f"No tables found in schema '{schema_name}'. "
                    "Check schema name and DB permissions."
                )

            _update_status(db_id, "syncing", "extracting_schema",
                           f"Extracted {len(raw_tables)} tables.")

            # ------------------------------------------------------------------
            # Step 2: LLM description generation
            # ------------------------------------------------------------------
            _update_status(db_id, "syncing", "generating_descriptions",
                           f"Generating LLM descriptions for {len(raw_tables)} tables...")

            enriched_tables = generate_descriptions(
                tables=raw_tables,
                org_id=org_id,
                db_id=db_id,
            )

            _update_status(db_id, "syncing", "generating_descriptions",
                           "Descriptions generated.")

            # ------------------------------------------------------------------
            # Step 3: Vector indexing
            # ------------------------------------------------------------------
            _update_status(db_id, "syncing", "indexing",
                           f"Indexing {len(enriched_tables)} tables into vector store...")

            self.vector_store.index_schemas(
                enriched_tables,
                org_id=org_id,
                db_id=db_id,
            )

            # ------------------------------------------------------------------
            # Step 4: Mark as synced
            # ------------------------------------------------------------------
            self.registry.update_sync_status(db_id, "synced")
            _sync_status[db_id].update({
                "status":      "synced",
                "step":        "complete",
                "message":     f"Successfully indexed {len(enriched_tables)} tables.",
                "finished_at": datetime.utcnow().isoformat(),
            })
            logger.info(
                f"MetadataPipeline [{db_id}]: Pipeline complete. "
                f"{len(enriched_tables)} tables indexed."
            )

        except Exception as e:
            error_msg = str(e)
            logger.error(f"MetadataPipeline [{db_id}]: Pipeline FAILED — {error_msg}")
            logger.error(traceback.format_exc())
            self.registry.update_sync_status(db_id, "error")
            _sync_status[db_id].update({
                "status":      "error",
                "step":        "failed",
                "message":     error_msg,
                "finished_at": datetime.utcnow().isoformat(),
                "error":       error_msg,
            })

    # -----------------------------------------------------------------------
    # Smart sync — only re-index changed/new tables
    # -----------------------------------------------------------------------

    def smart_sync(
        self,
        db_id: str,
        org_id: str,
        db_type: str,
        schema_name: str,
    ) -> None:
        """
        Schema-drift detection sync. Fetches live schema and compares against
        what's currently indexed; only processes tables that are new or changed.

        Args:
            db_id, org_id, db_type, schema_name: same as run()
        """
        _sync_status[db_id] = {
            "db_id":       db_id,
            "status":      "syncing",
            "step":        "diffing",
            "message":     "Detecting schema drift...",
            "started_at":  datetime.utcnow().isoformat(),
            "finished_at": None,
            "error":       None,
        }

        try:
            self.registry.update_sync_status(db_id, "syncing")

            # 1. Live tables from the actual DB
            _update_status(db_id, "syncing", "diffing", "Fetching live table list...")
            live_tables = set(fetch_tables_in_schema(db_id, db_type, schema_name))

            # 2. Currently indexed tables from vector store
            indexed_data = self.vector_store.get_all_indexed_tables(
                org_id=org_id, db_id=db_id
            )
            indexed_metas = indexed_data.get("metadatas", [])
            indexed_tables = {m.get("table_name") for m in indexed_metas if m.get("table_name")}

            # 3. Diff
            new_tables     = live_tables - indexed_tables
            removed_tables = indexed_tables - live_tables
            # Re-extract all existing tables to catch column changes
            existing_tables = live_tables & indexed_tables

            logger.info(
                f"MetadataPipeline [{db_id}] SmartSync: "
                f"new={len(new_tables)}, removed={len(removed_tables)}, "
                f"existing={len(existing_tables)}"
            )

            # 4. Remove deleted tables from vector store
            if removed_tables:
                _update_status(db_id, "syncing", "diffing",
                               f"Removing {len(removed_tables)} deleted tables...")
                from storage.schema_setup import make_table_id, make_column_id
                for t in removed_tables:
                    try:
                        # Delete from all 3 collections by org+db filter narrowed to table
                        for col in [
                            self.vector_store.table_collection,
                            self.vector_store.column_collection,
                            self.vector_store.value_collection,
                        ]:
                            where = {
                                "$and": [
                                    {"org_id": {"$eq": org_id}},
                                    {"db_id":  {"$eq": db_id}},
                                    {"table_name": {"$eq": t}},
                                ]
                            }
                            res = col.get(where=where)
                            ids = res.get("ids", [])
                            if ids:
                                col.delete(ids=ids)
                    except Exception as e:
                        logger.warning(
                            f"MetadataPipeline: Could not delete table '{t}' — {e}"
                        )

            # 5. Re-extract + re-index new and existing tables
            tables_to_process = list(new_tables | existing_tables)
            if not tables_to_process:
                _update_status(db_id, "synced", "complete", "Schema is up to date.")
                self.registry.update_sync_status(db_id, "synced")
                _sync_status[db_id]["finished_at"] = datetime.utcnow().isoformat()
                return

            _update_status(db_id, "syncing", "extracting_schema",
                           f"Extracting {len(tables_to_process)} tables...")
            extractor = SchemaExtractor(db_id=db_id, db_type=db_type, org_id=org_id)
            raw_tables = extractor.extract_full_metadata(
                schema_name=schema_name,
                table_names=tables_to_process
            )

            _update_status(db_id, "syncing", "generating_descriptions",
                           f"Generating LLM descriptions for {len(raw_tables)} tables...")
            enriched_tables = generate_descriptions(
                tables=raw_tables, org_id=org_id, db_id=db_id
            )

            _update_status(db_id, "syncing", "indexing",
                           f"Indexing {len(enriched_tables)} tables...")
            self.vector_store.index_schemas(
                enriched_tables, org_id=org_id, db_id=db_id
            )

            self.registry.update_sync_status(db_id, "synced")
            _sync_status[db_id].update({
                "status":      "synced",
                "step":        "complete",
                "message":     (
                    f"Sync complete: {len(new_tables)} new, "
                    f"{len(removed_tables)} removed, "
                    f"{len(existing_tables)} updated."
                ),
                "finished_at": datetime.utcnow().isoformat(),
            })
            logger.info(f"MetadataPipeline [{db_id}]: Smart sync complete.")

        except Exception as e:
            error_msg = str(e)
            logger.error(f"MetadataPipeline [{db_id}]: Smart sync FAILED — {error_msg}")
            logger.error(traceback.format_exc())
            self.registry.update_sync_status(db_id, "error")
            _sync_status[db_id].update({
                "status":      "error",
                "step":        "failed",
                "message":     error_msg,
                "finished_at": datetime.utcnow().isoformat(),
                "error":       error_msg,
            })
