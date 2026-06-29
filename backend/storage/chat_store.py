"""
chat_store.py
=============
Persistent chat history storage.

Two tables (scoped by org_id + user_id):
  - chat_conversations : one row per chat thread (like a ChatGPT conversation)
  - chat_messages      : one row per user/assistant message, including the full
                          SQL, tabular data and chart HTML so they can be
                          re-rendered exactly when the chat is reopened.

All JSON-valued columns use JSONB so they round-trip cleanly.
"""

from __future__ import annotations

import json
import traceback
from typing import Any, Dict, List, Optional

import psycopg2.extras

from storage.schema_manager import get_db_connection, release_db_connection
from utils.logger import logger


# ---------------------------------------------------------------------------
# Schema bootstrap
# ---------------------------------------------------------------------------

_DDL = """
CREATE TABLE IF NOT EXISTS chat_conversations (
    conversation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          TEXT NOT NULL,
    user_id         UUID NOT NULL,
    db_id           TEXT,
    title           TEXT NOT NULL DEFAULT 'New chat',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_chat_conv_org_user
    ON chat_conversations (org_id, user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS chat_messages (
    message_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL
                    REFERENCES chat_conversations(conversation_id) ON DELETE CASCADE,
    role            TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content         TEXT,
    sql             TEXT,
    query_type      TEXT,
    understanding   JSONB,
    data            JSONB,
    charts          JSONB,
    is_error        BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    steps           JSONB,
    duration        DOUBLE PRECISION,
    follow_up_questions JSONB
);

CREATE INDEX IF NOT EXISTS idx_chat_msgs_conv
    ON chat_messages (conversation_id, created_at);

"""


def ensure_chat_tables() -> None:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(_DDL)

        # Migrate chat_messages columns added after initial schema
        cur.execute("ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS steps JSONB;")
        cur.execute("ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS duration DOUBLE PRECISION;")
        cur.execute("ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS follow_up_questions JSONB;")

        # recommendation_queries: drop and recreate if schema is out of date
        # (this is a cache table — data loss is acceptable)
        cur.execute("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'recommendation_queries'
              AND column_name IN ('db_id', 'recommendations')
        """)
        present = {r[0] for r in cur.fetchall()}
        if present != {'db_id', 'recommendations'}:
            cur.execute("DROP TABLE IF EXISTS recommendation_queries;")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_queries (
                id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                org_id          TEXT NOT NULL,
                user_id         UUID NOT NULL,
                db_id           TEXT NOT NULL DEFAULT 'default',
                recommendations JSONB NOT NULL,
                created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
                UNIQUE (org_id, user_id, db_id)
            );
        """)

        conn.commit()
        cur.close()
        logger.info("chat_store: tables ensured.")
    except Exception as e:
        logger.error(f"chat_store.ensure_chat_tables failed — {e}")
        logger.error(traceback.format_exc())
        if conn:
            conn.rollback()
    finally:
        if conn:
            release_db_connection(conn)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _jsonb(value: Any) -> Optional[psycopg2.extras.Json]:
    """
    Wrap any Python value as a JSONB-safe psycopg2 adapter.

    SQL results commonly contain Decimal / datetime / date / UUID / bytes,
    none of which the default JSON encoder can handle. We pre-serialize
    through json.dumps(default=str) so those types become strings BEFORE
    psycopg2 ever sees them — otherwise the INSERT fails at execute time
    and the whole chat message (including charts) is lost.
    """
    if value is None:
        return None
    try:
        safe = json.loads(json.dumps(value, default=str))
        return psycopg2.extras.Json(safe)
    except Exception as e:
        logger.warning(f"chat_store._jsonb: could not serialize value — {e}")
        return None


def _row_to_conv(row) -> Dict[str, Any]:
    return {
        "conversation_id": str(row[0]),
        "org_id":          row[1],
        "user_id":         str(row[2]),
        "db_id":           row[3],
        "title":           row[4],
        "created_at":      row[5].isoformat() if row[5] else None,
        "updated_at":      row[6].isoformat() if row[6] else None,
    }


def _row_to_msg(row) -> Dict[str, Any]:
    msg = {
        "message_id":     str(row[0]),
        "role":           row[1],
        "content":        row[2],
        "sql":            row[3],
        "query_type":     row[4],
        "understanding":  row[5],
        "data":           row[6],
        "charts":         row[7],
        "is_error":       bool(row[8]),
        "created_at":     row[9].isoformat() if row[9] else None,
    }
    if len(row) > 10:
        msg["steps"] = row[10]
    if len(row) > 11:
        msg["duration"] = row[11]
    if len(row) > 12:
        msg["follow_up_questions"] = row[12]
    return msg


# ---------------------------------------------------------------------------
# Conversation CRUD
# ---------------------------------------------------------------------------

def create_conversation(
    org_id: str,
    user_id: str,
    db_id: Optional[str] = None,
    title: str = "New chat",
) -> Dict[str, Any]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO chat_conversations (org_id, user_id, db_id, title)
            VALUES (%s, %s, %s, %s)
            RETURNING conversation_id, org_id, user_id, db_id, title, created_at, updated_at
            """,
            (org_id, user_id, db_id, (title or "New chat")[:200]),
        )
        row = cur.fetchone()
        conn.commit()
        cur.close()
        return _row_to_conv(row)
    finally:
        if conn:
            release_db_connection(conn)


def list_conversations(org_id: str, user_id: str, limit: int = 100) -> List[Dict[str, Any]]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT c.conversation_id, c.org_id, c.user_id, c.db_id, c.title,
                   c.created_at, c.updated_at,
                   (SELECT COUNT(*) FROM chat_messages m WHERE m.conversation_id = c.conversation_id) AS msg_count
            FROM chat_conversations c
            WHERE c.org_id = %s AND c.user_id = %s
            ORDER BY c.updated_at DESC
            LIMIT %s
            """,
            (org_id, user_id, limit),
        )
        rows = cur.fetchall()
        cur.close()
        out = []
        for r in rows:
            d = _row_to_conv(r[:7])
            d["message_count"] = int(r[7] or 0)
            out.append(d)
        return out
    finally:
        if conn:
            release_db_connection(conn)


def get_conversation(conversation_id: str, org_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT conversation_id, org_id, user_id, db_id, title, created_at, updated_at
            FROM chat_conversations
            WHERE conversation_id = %s AND org_id = %s AND user_id = %s
            """,
            (conversation_id, org_id, user_id),
        )
        row = cur.fetchone()
        cur.close()
        return _row_to_conv(row) if row else None
    finally:
        if conn:
            release_db_connection(conn)


def rename_conversation(conversation_id: str, org_id: str, user_id: str, title: str) -> bool:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE chat_conversations
            SET title = %s, updated_at = now()
            WHERE conversation_id = %s AND org_id = %s AND user_id = %s
            """,
            ((title or "Untitled")[:200], conversation_id, org_id, user_id),
        )
        ok = cur.rowcount > 0
        conn.commit()
        cur.close()
        return ok
    finally:
        if conn:
            release_db_connection(conn)


def delete_conversation(conversation_id: str, org_id: str, user_id: str) -> bool:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            DELETE FROM chat_conversations
            WHERE conversation_id = %s AND org_id = %s AND user_id = %s
            """,
            (conversation_id, org_id, user_id),
        )
        ok = cur.rowcount > 0
        conn.commit()
        cur.close()
        return ok
    finally:
        if conn:
            release_db_connection(conn)


def delete_conversations_by_db(org_id: str, db_id: str) -> int:
    """
    Delete all chat conversations (and their messages via CASCADE) that were
    run against this db_id. Returns the number of conversations deleted.
    """
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM chat_conversations WHERE org_id = %s AND db_id = %s",
            (org_id, db_id),
        )
        count = cur.rowcount
        conn.commit()
        cur.close()
        logger.info(f"chat_store: deleted {count} conversations for org={org_id} db={db_id}")
        return count
    except Exception as e:
        logger.error(f"chat_store.delete_conversations_by_db failed — {e}")
        if conn:
            conn.rollback()
        return 0
    finally:
        if conn:
            release_db_connection(conn)


def _touch_conversation(cur, conversation_id: str) -> None:
    cur.execute(
        "UPDATE chat_conversations SET updated_at = now() WHERE conversation_id = %s",
        (conversation_id,),
    )


# ---------------------------------------------------------------------------
# Message CRUD
# ---------------------------------------------------------------------------

def add_message(
    conversation_id: str,
    role: str,
    content: str = "",
    sql: Optional[str] = None,
    query_type: Optional[str] = None,
    understanding: Any = None,
    data: Any = None,
    charts: Any = None,
    is_error: bool = False,
    steps: Any = None,
    duration: Optional[float] = None,
    follow_up_questions: Any = None,
) -> Dict[str, Any]:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO chat_messages
                (conversation_id, role, content, sql, query_type,
                 understanding, data, charts, is_error, steps, duration, follow_up_questions)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING message_id, role, content, sql, query_type,
                      understanding, data, charts, is_error, created_at, steps, duration, follow_up_questions
            """,
            (
                conversation_id, role, content or "", sql, query_type,
                _jsonb(understanding), _jsonb(data), _jsonb(charts),
                bool(is_error), _jsonb(steps), duration, _jsonb(follow_up_questions),
            ),
        )
        row = cur.fetchone()
        _touch_conversation(cur, conversation_id)
        conn.commit()
        cur.close()
        return _row_to_msg(row)
    finally:
        if conn:
            release_db_connection(conn)


def list_messages(conversation_id: str, org_id: str, user_id: str) -> Optional[List[Dict[str, Any]]]:
    """Returns None if the conversation does not belong to this user/org."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Ownership check
        cur.execute(
            "SELECT 1 FROM chat_conversations "
            "WHERE conversation_id = %s AND org_id = %s AND user_id = %s",
            (conversation_id, org_id, user_id),
        )
        if not cur.fetchone():
            cur.close()
            return None

        cur.execute(
            """
            SELECT message_id, role, content, sql, query_type,
                   understanding, data, charts, is_error, created_at, steps, duration, follow_up_questions
            FROM chat_messages
            WHERE conversation_id = %s
            ORDER BY created_at ASC, message_id ASC
            """,
            (conversation_id,),
        )
        rows = cur.fetchall()
        cur.close()
        return [_row_to_msg(r) for r in rows]
    finally:
        if conn:
            release_db_connection(conn)


def edit_message_and_truncate_history(
    conversation_id: str,
    message_id: str,
    new_content: str,
    org_id: str,
    user_id: str,
) -> bool:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        # 1. Ownership check of conversation
        cur.execute(
            "SELECT 1 FROM chat_conversations "
            "WHERE conversation_id = %s AND org_id = %s AND user_id = %s",
            (conversation_id, org_id, user_id),
        )
        if not cur.fetchone():
            cur.close()
            return False

        # 2. Get target message created_at
        cur.execute(
            "SELECT created_at FROM chat_messages WHERE message_id = %s AND conversation_id = %s",
            (message_id, conversation_id),
        )
        row = cur.fetchone()
        if not row:
            cur.close()
            return False
        target_created_at = row[0]

        # 3. Delete subsequent messages
        cur.execute(
            "DELETE FROM chat_messages WHERE conversation_id = %s AND created_at > %s",
            (conversation_id, target_created_at),
        )

        # 4. Update the target message
        cur.execute(
            "UPDATE chat_messages SET content = %s, sql = NULL, query_type = NULL, "
            "understanding = NULL, data = NULL, charts = NULL, is_error = FALSE, "
            "steps = NULL, duration = NULL "
            "WHERE message_id = %s AND conversation_id = %s",
            (new_content, message_id, conversation_id),
        )

        # 5. Touch the conversation to update its updated_at
        _touch_conversation(cur, conversation_id)

        conn.commit()
        cur.close()
        return True
    except Exception as e:
        logger.error(f"chat_store.edit_message_and_truncate_history failed — {e}")
        if conn:
            conn.rollback()
        return False
    finally:
        if conn:
            release_db_connection(conn)
# ---------------------------------------------------------------------------
# Recommendation queries cache
# ---------------------------------------------------------------------------

def get_stored_recommendations(
    org_id: str,
    user_id: str,
    db_id: str,
) -> Optional[List[Dict[str, Any]]]:
    """
    Fetch cached recommendations from recommendation_queries for the given
    (org_id, user_id, db_id) tuple. Returns the recommendations list or None
    if no cached entry exists.
    """
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT recommendations
            FROM recommendation_queries
            WHERE org_id = %s AND user_id = %s AND db_id = %s
            """,
            (org_id, user_id, db_id),
        )
        row = cur.fetchone()
        cur.close()
        if row is None:
            return None
        recommendations = row[0]
        if isinstance(recommendations, list):
            return recommendations
        return None
    except Exception as e:
        logger.error(f"chat_store.get_stored_recommendations failed — {e}")
        return None
    finally:
        if conn:
            release_db_connection(conn)


def save_recommendations(
    org_id: str,
    user_id: str,
    db_id: str,
    recommendations: List[Dict[str, Any]],
) -> bool:
    """
    Upsert recommendations into recommendation_queries for the given
    (org_id, user_id, db_id) tuple. Updates updated_at on conflict.
    Returns True on success.
    """
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO recommendation_queries (org_id, user_id, db_id, recommendations)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (org_id, user_id, db_id)
            DO UPDATE SET
                recommendations = EXCLUDED.recommendations,
                updated_at      = now()
            """,
            (org_id, user_id, db_id, _jsonb(recommendations)),
        )
        conn.commit()
        cur.close()
        return True
    except Exception as e:
        logger.error(f"chat_store.save_recommendations failed — {e}")
        if conn:
            conn.rollback()
        return False
    finally:
        if conn:
            release_db_connection(conn)
