"""
org_store.py
============
Persistent storage for organization-level settings.
"""

from __future__ import annotations

import json
import traceback
from typing import Any, Dict, Optional

import psycopg2.extras

from storage.schema_manager import get_db_connection, release_db_connection
from utils.logger import logger

# ---------------------------------------------------------------------------
# Schema bootstrap
# ---------------------------------------------------------------------------

_DDL = """
CREATE TABLE IF NOT EXISTS organization_settings (
    org_id          TEXT PRIMARY KEY,
    settings        JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

def ensure_org_tables() -> None:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(_DDL)
        conn.commit()
        cur.close()
        logger.info("org_store: tables ensured.")
    except Exception as e:
        logger.error(f"org_store.ensure_org_tables failed — {e}")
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
    if value is None:
        return None
    try:
        safe = json.loads(json.dumps(value, default=str))
        return psycopg2.extras.Json(safe)
    except Exception as e:
        logger.warning(f"org_store._jsonb: could not serialize value — {e}")
        return None

# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

def get_org_settings(org_id: str) -> Dict[str, Any]:
    """
    Returns the settings for an organization.
    If no settings exist, returns an empty dict.
    """
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT settings
            FROM organization_settings
            WHERE org_id = %s
            """,
            (org_id,)
        )
        row = cur.fetchone()
        cur.close()

        if row and row[0]:
            return row[0]
        return {}
    except Exception as e:
        logger.error(f"org_store.get_org_settings failed for {org_id} — {e}")
        return {}
    finally:
        if conn:
            release_db_connection(conn)

def update_org_settings(org_id: str, settings: Dict[str, Any]) -> bool:
    """
    Updates the settings for an organization (upsert).
    """
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO organization_settings (org_id, settings, updated_at)
            VALUES (%s, %s, now())
            ON CONFLICT (org_id) DO UPDATE
            SET settings = EXCLUDED.settings,
                updated_at = EXCLUDED.updated_at
            """,
            (org_id, _jsonb(settings))
        )
        conn.commit()
        cur.close()
        return True
    except Exception as e:
        logger.error(f"org_store.update_org_settings failed for {org_id} — {e}")
        logger.error(traceback.format_exc())
        if conn:
            conn.rollback()
        return False
    finally:
        if conn:
            release_db_connection(conn)
