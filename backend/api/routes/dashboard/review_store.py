"""
review_store.py  (dashboard package)
======================================
Persistent storage for dashboard KPI review workflow.

Tables:
  dashboard_reviews     — one row per (org_id, db_id, user_id): overall dashboard review status
  dashboard_kpi_reviews — one row per (org_id, db_id, user_id, component_id): per-KPI decision
"""

from __future__ import annotations

import traceback
from typing import Any, Dict, List, Optional

from storage.schema_manager import get_db_connection, release_db_connection
from utils.logger import logger

# ── DDL ──────────────────────────────────────────────────────────────────────

_DDL_REVIEWS = """
CREATE TABLE IF NOT EXISTS dashboard_reviews (
    id           SERIAL PRIMARY KEY,
    org_id       TEXT NOT NULL,
    db_id        TEXT NOT NULL,
    user_id      TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'review_pending',
    confirmed_at TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_dashboard_review UNIQUE (org_id, db_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_dashboard_reviews_lookup
    ON dashboard_reviews (org_id, db_id, user_id);
"""

_DDL_KPI_REVIEWS = """
CREATE TABLE IF NOT EXISTS dashboard_kpi_reviews (
    id              SERIAL PRIMARY KEY,
    org_id          TEXT NOT NULL,
    db_id           TEXT NOT NULL,
    user_id         TEXT NOT NULL,
    component_id    TEXT NOT NULL,
    component_title TEXT,
    status          TEXT NOT NULL DEFAULT 'unreviewed',
    comment         TEXT,
    reviewed_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_kpi_review UNIQUE (org_id, db_id, user_id, component_id)
);
CREATE INDEX IF NOT EXISTS idx_kpi_reviews_lookup
    ON dashboard_kpi_reviews (org_id, db_id, user_id);
"""


def ensure_review_tables() -> None:
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(_DDL_REVIEWS)
        cur.execute(_DDL_KPI_REVIEWS)
        conn.commit()
        cur.close()
        logger.info("review_store: tables ensured.")
    except Exception as e:
        logger.error(f"review_store.ensure_review_tables failed — {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            release_db_connection(conn)


# ── Dashboard-level review status ────────────────────────────────────────────

def get_dashboard_review(
    org_id: str, db_id: str, user_id: str
) -> Dict[str, Any]:
    """Return the review record for this user+db (defaults to review_pending if none)."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT status, confirmed_at, created_at, updated_at
            FROM dashboard_reviews
            WHERE org_id = %s AND db_id = %s AND user_id = %s
            """,
            (org_id, db_id, user_id),
        )
        row = cur.fetchone()
        cur.close()
        if not row:
            return {"status": "review_pending", "confirmed_at": None}
        return {
            "status":       row[0],
            "confirmed_at": row[1].isoformat() if row[1] else None,
            "created_at":   row[2].isoformat() if row[2] else None,
            "updated_at":   row[3].isoformat() if row[3] else None,
        }
    except Exception as e:
        logger.error(f"review_store.get_dashboard_review failed — {e}")
        return {"status": "review_pending", "confirmed_at": None}
    finally:
        if conn:
            release_db_connection(conn)


def confirm_dashboard_review(org_id: str, db_id: str, user_id: str) -> bool:
    """Mark this user's dashboard review as confirmed."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO dashboard_reviews (org_id, db_id, user_id, status, confirmed_at, updated_at)
            VALUES (%s, %s, %s, 'confirmed', now(), now())
            ON CONFLICT (org_id, db_id, user_id) DO UPDATE
                SET status       = 'confirmed',
                    confirmed_at = now(),
                    updated_at   = now()
            """,
            (org_id, db_id, user_id),
        )
        conn.commit()
        cur.close()
        logger.info(f"review_store: dashboard confirmed for org={org_id} db={db_id} user={user_id}")
        return True
    except Exception as e:
        logger.error(f"review_store.confirm_dashboard_review failed — {e}")
        logger.error(traceback.format_exc())
        if conn:
            conn.rollback()
        return False
    finally:
        if conn:
            release_db_connection(conn)


def reset_dashboard_review(org_id: str, db_id: str, user_id: str) -> None:
    """Reset to review_pending — called when dashboard is regenerated."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO dashboard_reviews (org_id, db_id, user_id, status, confirmed_at, updated_at)
            VALUES (%s, %s, %s, 'review_pending', NULL, now())
            ON CONFLICT (org_id, db_id, user_id) DO UPDATE
                SET status       = 'review_pending',
                    confirmed_at = NULL,
                    updated_at   = now()
            """,
            (org_id, db_id, user_id),
        )
        conn.commit()
        cur.close()
        logger.info(f"review_store: reset to review_pending for org={org_id} db={db_id} user={user_id}")
    except Exception as e:
        logger.error(f"review_store.reset_dashboard_review failed — {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            release_db_connection(conn)


# ── KPI-level review actions ─────────────────────────────────────────────────

def upsert_kpi_review(
    org_id: str,
    db_id: str,
    user_id: str,
    component_id: str,
    component_title: str,
    status: str,
    comment: Optional[str] = None,
) -> bool:
    """Accept or reject a single KPI. status must be 'accepted' or 'rejected'."""
    if status not in ("accepted", "rejected"):
        logger.warning(f"review_store.upsert_kpi_review: invalid status '{status}'")
        return False

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO dashboard_kpi_reviews
                (org_id, db_id, user_id, component_id, component_title, status, comment, reviewed_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, now())
            ON CONFLICT (org_id, db_id, user_id, component_id) DO UPDATE
                SET component_title = EXCLUDED.component_title,
                    status          = EXCLUDED.status,
                    comment         = EXCLUDED.comment,
                    reviewed_at     = now()
            """,
            (org_id, db_id, user_id, component_id, component_title, status, comment),
        )
        conn.commit()
        cur.close()
        logger.info(
            f"review_store: KPI '{component_id}' → '{status}' "
            f"for org={org_id} db={db_id} user={user_id}"
        )
        return True
    except Exception as e:
        logger.error(f"review_store.upsert_kpi_review failed — {e}")
        logger.error(traceback.format_exc())
        if conn:
            conn.rollback()
        return False
    finally:
        if conn:
            release_db_connection(conn)


def get_kpi_reviews(
    org_id: str, db_id: str, user_id: str
) -> List[Dict[str, Any]]:
    """Return all KPI review records for this user+db."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT component_id, component_title, status, comment, reviewed_at
            FROM dashboard_kpi_reviews
            WHERE org_id = %s AND db_id = %s AND user_id = %s
            ORDER BY reviewed_at DESC
            """,
            (org_id, db_id, user_id),
        )
        rows = cur.fetchall()
        cur.close()
        return [
            {
                "component_id":    r[0],
                "component_title": r[1],
                "status":          r[2],
                "comment":         r[3],
                "reviewed_at":     r[4].isoformat() if r[4] else None,
            }
            for r in rows
        ]
    except Exception as e:
        logger.error(f"review_store.get_kpi_reviews failed — {e}")
        return []
    finally:
        if conn:
            release_db_connection(conn)


def restore_kpi_review(
    org_id: str, db_id: str, user_id: str, component_id: str
) -> bool:
    """Remove the review decision for a KPI (restores it to active/unreviewed)."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            DELETE FROM dashboard_kpi_reviews
            WHERE org_id = %s AND db_id = %s AND user_id = %s AND component_id = %s
            """,
            (org_id, db_id, user_id, component_id),
        )
        conn.commit()
        cur.close()
        logger.info(f"review_store: KPI '{component_id}' restored for org={org_id} db={db_id} user={user_id}")
        return True
    except Exception as e:
        logger.error(f"review_store.restore_kpi_review failed — {e}")
        if conn:
            conn.rollback()
        return False
    finally:
        if conn:
            release_db_connection(conn)
