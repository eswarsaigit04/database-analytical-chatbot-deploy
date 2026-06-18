"""
notifications/store.py
======================
Persistent storage for user notifications.

Table: notifications
  - Scoped per (org_id, user_id)
  - Capped at 50 most recent on fetch
  - Types: 'chat_completed', 'sync_completed'
"""

from __future__ import annotations

import traceback
from typing import Any, Dict, List, Optional

from storage.schema_manager import db_cursor
from utils.logger import logger


_DDL = """
CREATE TABLE IF NOT EXISTS notifications (
    id          SERIAL PRIMARY KEY,
    org_id      TEXT NOT NULL,
    user_id     TEXT NOT NULL,
    type        TEXT NOT NULL,
    message     TEXT NOT NULL,
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_read     BOOLEAN NOT NULL DEFAULT false,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_notifications_user
    ON notifications (org_id, user_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_notifications_chat_dedup
    ON notifications (org_id, user_id, (metadata->>'conversation_id'))
    WHERE type = 'chat_completed';
"""


def ensure_notifications_table() -> None:
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(_DDL)
        logger.info("notifications store: table ensured.")
    except Exception as e:
        logger.error(f"notifications.ensure_notifications_table failed — {e}")


def create_notification(
    org_id: str,
    user_id: str,
    type: str,
    message: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Insert a new notification row. Returns the created row or None on failure."""
    import psycopg2.extras
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO notifications (org_id, user_id, type, message, metadata)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                RETURNING id, org_id, user_id, type, message, metadata, is_read, created_at
                """,
                (org_id, user_id, type, message,
                 psycopg2.extras.Json(metadata or {})),
            )
            row = cur.fetchone()
        if not row:
            return None
        return _row_to_dict(row)
    except Exception as e:
        logger.error(f"notifications.create_notification failed — {e}")
        logger.error(traceback.format_exc())
        return None


def list_notifications(org_id: str, user_id: str) -> List[Dict[str, Any]]:
    """Return the 50 most recent notifications for a user, newest first."""
    try:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT id, org_id, user_id, type, message, metadata, is_read, created_at
                FROM notifications
                WHERE org_id = %s AND user_id = %s
                ORDER BY created_at DESC
                LIMIT 50
                """,
                (org_id, user_id),
            )
            rows = cur.fetchall()
        return [_row_to_dict(r) for r in rows]
    except Exception as e:
        logger.error(f"notifications.list_notifications failed — {e}")
        return []


def mark_notification_read(notification_id: int, org_id: str, user_id: str) -> bool:
    """Mark a single notification as read. Scoped to org+user for safety."""
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE notifications
                SET is_read = true
                WHERE id = %s AND org_id = %s AND user_id = %s
                """,
                (notification_id, org_id, user_id),
            )
        return True
    except Exception as e:
        logger.error(f"notifications.mark_notification_read failed — {e}")
        return False


def clear_all_notifications(org_id: str, user_id: str) -> bool:
    """Permanently delete all notifications for a user."""
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                "DELETE FROM notifications WHERE org_id = %s AND user_id = %s",
                (org_id, user_id),
            )
        return True
    except Exception as e:
        logger.error(f"notifications.clear_all_notifications failed — {e}")
        return False


def _row_to_dict(row) -> Dict[str, Any]:
    return {
        "id":         row[0],
        "org_id":     row[1],
        "user_id":    row[2],
        "type":       row[3],
        "message":    row[4],
        "metadata":   row[5] or {},
        "is_read":    row[6],
        "created_at": row[7].isoformat() if row[7] else None,
    }
