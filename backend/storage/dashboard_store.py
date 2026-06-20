"""
dashboard_store.py
==================
Persistent storage for AI-generated dashboard configurations.

Table: dashboard_configs
  - Cached per (org_id, db_id) with a TTL check at read time.
  - `components` JSONB stores the full list of rendered component results
    (data + chart HTML) so repeated loads don't re-call the LLM or re-run SQL.
"""

from __future__ import annotations

import json
import traceback
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

import psycopg2.extras

from storage.schema_manager import db_cursor
from utils.logger import logger

CACHE_TTL_HOURS = 1  # cached dashboard is valid for 1 hour

_DDL = """
CREATE TABLE IF NOT EXISTS dashboard_configs (
    id           SERIAL PRIMARY KEY,
    org_id       TEXT NOT NULL,
    db_id        TEXT NOT NULL,
    user_id      TEXT,
    title        TEXT,
    components   JSONB,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_dashboard_org_db UNIQUE (org_id, db_id)
);
"""

# Migrate existing table — safe to run on every startup (IF NOT EXISTS / no-op)
_DDL_MIGRATE = """
ALTER TABLE dashboard_configs ADD COLUMN IF NOT EXISTS user_id TEXT;
"""

# Separate table for LLM-generated SQL plans, keyed by schema fingerprint.
# No TTL — invalidated only when the schema changes (fingerprint mismatch).
_DDL_LLM = """
CREATE TABLE IF NOT EXISTS dashboard_llm_configs (
    id                 SERIAL PRIMARY KEY,
    org_id             TEXT NOT NULL,
    db_id              TEXT NOT NULL,
    user_id            TEXT,
    schema_fingerprint TEXT NOT NULL,
    title              TEXT,
    llm_config         JSONB,
    generated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_llm_config_org_db UNIQUE (org_id, db_id)
);
"""

# Per-component execution telemetry for measuring quality and failure rates (#15)
_DDL_EVENTS = """
CREATE TABLE IF NOT EXISTS dashboard_component_events (
    id               SERIAL PRIMARY KEY,
    org_id           TEXT NOT NULL,
    db_id            TEXT NOT NULL,
    user_id          TEXT,
    comp_id          TEXT NOT NULL,
    comp_type        TEXT NOT NULL,
    event            TEXT NOT NULL,
    sql_elapsed_ms   INT,
    total_elapsed_ms INT,
    error_msg        TEXT,
    recorded_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_comp_events_org_db
    ON dashboard_component_events (org_id, db_id, recorded_at DESC);
"""

# Tracks every distinct user who has viewed a dashboard (audit + analytics)
_DDL_USERS = """
CREATE TABLE IF NOT EXISTS dashboard_analytics_users (
    id           SERIAL PRIMARY KEY,
    user_id      TEXT NOT NULL,
    org_id       TEXT NOT NULL,
    email        TEXT,
    name         TEXT,
    first_seen   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_dashboard_analytics_user_org UNIQUE (user_id, org_id)
);
CREATE INDEX IF NOT EXISTS idx_dashboard_analytics_users_org
    ON dashboard_analytics_users (org_id, last_seen DESC);
"""

# Tracks each dashboard view session per user (for usage analytics)
_DDL_USER_SESSIONS = """
CREATE TABLE IF NOT EXISTS dashboard_analytics_sessions (
    id           SERIAL PRIMARY KEY,
    user_id      TEXT NOT NULL,
    org_id       TEXT NOT NULL,
    db_id        TEXT NOT NULL,
    session_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    source       TEXT DEFAULT 'web'
);
CREATE INDEX IF NOT EXISTS idx_dashboard_analytics_sessions_user
    ON dashboard_analytics_sessions (user_id, org_id, session_at DESC);
CREATE INDEX IF NOT EXISTS idx_dashboard_analytics_sessions_org_db
    ON dashboard_analytics_sessions (org_id, db_id, session_at DESC);
"""


def ensure_dashboard_table() -> None:
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(_DDL)
            cur.execute(_DDL_MIGRATE)       # add user_id column to existing dashboard_configs rows
            cur.execute(_DDL_LLM)
            cur.execute(_DDL_EVENTS)
            cur.execute(_DDL_USERS)
            cur.execute(_DDL_USER_SESSIONS)
        logger.info("dashboard_store: all tables ensured.")
    except Exception as e:
        logger.error(f"dashboard_store.ensure_dashboard_table failed — {e}")


def _jsonb(value: Any) -> Optional[psycopg2.extras.Json]:
    if value is None:
        return None
    try:
        safe = json.loads(json.dumps(value, default=str))
        return psycopg2.extras.Json(safe)
    except Exception as e:
        logger.warning(f"dashboard_store._jsonb: could not serialize — {e}")
        return None


def get_dashboard(org_id: str, db_id: str) -> Optional[Dict[str, Any]]:
    """
    Return cached dashboard if it exists and is within TTL.
    Returns None if no cache or cache is stale.
    """
    try:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT title, components, generated_at
                FROM dashboard_configs
                WHERE org_id = %s AND db_id = %s
                """,
                (org_id, db_id),
            )
            row = cur.fetchone()
        if not row:
            return None

        title, components, generated_at = row[0], row[1], row[2]

        # TTL check
        if generated_at:
            age = datetime.now(timezone.utc) - generated_at.replace(tzinfo=timezone.utc)
            if age > timedelta(hours=CACHE_TTL_HOURS):
                return None
        
        logger.info(f"Dashboard for {org_id} and {db_id} found in cache.")
        # logger.info(f"Dashboard title: {title}")
        # logger.info(f"Dashboard components: {components}")
        # logger.info(f"Dashboard generated at: {generated_at}")

        return {
            "title": title or "Database Dashboard",
            "components": components or [],
            "generated_at": generated_at.isoformat() if generated_at else None,
        }
    except Exception as e:
        logger.error(f"dashboard_store.get_dashboard failed — {e}")
        return None


def save_dashboard(
    org_id: str,
    db_id: str,
    title: str,
    components: List[Dict[str, Any]],
    user_id: Optional[str] = None,
) -> None:
    """Upsert a dashboard config (insert or update if already exists)."""
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO dashboard_configs (org_id, db_id, user_id, title, components, generated_at)
                VALUES (%s, %s, %s, %s, %s, now())
                ON CONFLICT (org_id, db_id) DO UPDATE
                    SET user_id      = EXCLUDED.user_id,
                        title        = EXCLUDED.title,
                        components   = EXCLUDED.components,
                        generated_at = now()
                """,
                (org_id, db_id, user_id, title or "Database Dashboard", _jsonb(components)),
            )
        logger.info(f"dashboard_store: saved {len(components)} components for org={org_id} db={db_id} user={user_id}")
    except Exception as e:
        logger.error(f"dashboard_store.save_dashboard failed — {e}")
        logger.error(traceback.format_exc())


def delete_dashboard(org_id: str, db_id: str) -> None:
    """Delete cached dashboard to force regeneration on next request."""
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                "DELETE FROM dashboard_configs WHERE org_id = %s AND db_id = %s",
                (org_id, db_id),
            )
        logger.info(f"dashboard_store: deleted cache for org={org_id} db={db_id}")
    except Exception as e:
        logger.error(f"dashboard_store.delete_dashboard failed — {e}")


def delete_llm_config(org_id: str, db_id: str) -> None:
    """Delete cached LLM-generated dashboard plan to force full regeneration (domain detection → KPI planning → SQL writing)."""
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                "DELETE FROM dashboard_llm_configs WHERE org_id = %s AND db_id = %s",
                (org_id, db_id),
            )
        logger.info(f"dashboard_store: deleted LLM config for org={org_id} db={db_id}")
    except Exception as e:
        logger.error(f"dashboard_store.delete_llm_config failed — {e}")


def get_llm_config(
    org_id: str, db_id: str, schema_fingerprint: str
) -> Optional[Dict[str, Any]]:
    """
    Return the cached LLM-generated dashboard plan if the schema fingerprint matches.
    Returns None on fingerprint mismatch or any DB error.
    """
    try:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT schema_fingerprint, title, llm_config, generated_at
                FROM dashboard_llm_configs
                WHERE org_id = %s AND db_id = %s
                """,
                (org_id, db_id),
            )
            row = cur.fetchone()
        if not row:
            return None
        cached_fp, title, llm_config, generated_at = row
        if cached_fp != schema_fingerprint:
            logger.info(
                f"dashboard_store.get_llm_config: fingerprint mismatch "
                f"(cached={cached_fp[:8]}... current={schema_fingerprint[:8]}...) — schema changed"
            )
            return None

        # TTL check: soft invalidate after 7 days to absorb system/model changes
        if generated_at:
            age = datetime.now(timezone.utc) - generated_at.replace(tzinfo=timezone.utc)
            if age > timedelta(days=7):
                logger.info(
                    f"dashboard_store.get_llm_config: config expired (>7 days old) for org={org_id} db={db_id}"
                )
                return None

        logger.info(
            f"dashboard_store.get_llm_config: cache hit (fingerprint={schema_fingerprint[:8]}...) "
            f"for org={org_id} db={db_id}"
        )
        return {"title": title or "Database Dashboard", **(llm_config or {})}
    except Exception as e:
        logger.error(f"dashboard_store.get_llm_config failed — {e}")
        return None


def save_llm_config(
    org_id: str,
    db_id: str,
    schema_fingerprint: str,
    title: str,
    llm_config: Dict[str, Any],
    user_id: Optional[str] = None,
) -> None:
    """Upsert the LLM-generated dashboard plan with its schema fingerprint."""
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO dashboard_llm_configs
                    (org_id, db_id, user_id, schema_fingerprint, title, llm_config, generated_at)
                VALUES (%s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (org_id, db_id) DO UPDATE
                    SET user_id            = EXCLUDED.user_id,
                        schema_fingerprint = EXCLUDED.schema_fingerprint,
                        title              = EXCLUDED.title,
                        llm_config         = EXCLUDED.llm_config,
                        generated_at       = now()
                """,
                (org_id, db_id, user_id, schema_fingerprint, title or "Database Dashboard", _jsonb(llm_config)),
            )
        logger.info(
            f"dashboard_store: saved LLM config (fp={schema_fingerprint[:8]}...) "
            f"for org={org_id} db={db_id} user={user_id}"
        )
    except Exception as e:
        logger.error(f"dashboard_store.save_llm_config failed — {e}")
        logger.error(traceback.format_exc())


def log_component_event(
    org_id: str,
    db_id: str,
    comp_id: str,
    comp_type: str,
    event: str,
    sql_elapsed_ms: Optional[int] = None,
    total_elapsed_ms: Optional[int] = None,
    error_msg: Optional[str] = None,
    user_id: Optional[str] = None,
) -> None:
    """
    Persist one component execution event (#15).
    event is one of: 'sql_success' | 'sql_error' | 'no_data' | 'chart_fail' | 'sql_repaired'
    Fire-and-forget — exceptions are swallowed so telemetry never breaks rendering.
    """
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO dashboard_component_events
                    (org_id, db_id, user_id, comp_id, comp_type, event,
                     sql_elapsed_ms, total_elapsed_ms, error_msg, recorded_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                """,
                (org_id, db_id, user_id, comp_id, comp_type, event,
                 sql_elapsed_ms, total_elapsed_ms, error_msg),
            )
    except Exception as e:
        logger.debug(f"dashboard_store.log_component_event swallowed error: {e}")


def bulk_log_component_events(events: List[Dict[str, Any]]) -> None:
    """
    Batched version of `log_component_event`. Inserts many event rows on a SINGLE
    pooled connection in one round-trip via `execute_values`, instead of one
    connection acquire per row.

    Each dict in `events` accepts the same keys as `log_component_event`:
        org_id, db_id, comp_id, comp_type, event,
        sql_elapsed_ms (opt), total_elapsed_ms (opt),
        error_msg (opt), user_id (opt)

    Fire-and-forget — any failure is swallowed so telemetry never breaks rendering.
    The original `log_component_event` is preserved for any caller that still
    writes one-event-at-a-time.
    """
    if not events:
        return
    try:
        rows = [
            (
                e.get("org_id"),
                e.get("db_id"),
                e.get("user_id"),
                e.get("comp_id", "?"),
                e.get("comp_type", ""),
                e.get("event", ""),
                e.get("sql_elapsed_ms"),
                e.get("total_elapsed_ms"),
                (e.get("error_msg") or None),
            )
            for e in events
        ]
        with db_cursor(commit=True) as cur:
            psycopg2.extras.execute_values(
                cur,
                """
                INSERT INTO dashboard_component_events
                    (org_id, db_id, user_id, comp_id, comp_type, event,
                     sql_elapsed_ms, total_elapsed_ms, error_msg, recorded_at)
                VALUES %s
                """,
                rows,
                template="(%s, %s, %s, %s, %s, %s, %s, %s, %s, now())",
                page_size=200,
            )
        logger.debug(f"dashboard_store.bulk_log_component_events: wrote {len(rows)} rows")
    except Exception as e:
        logger.debug(f"dashboard_store.bulk_log_component_events swallowed: {e}")


def record_dashboard_view(
    user_id: str,
    org_id: str,
    db_id: str,
    email: Optional[str] = None,
    name: Optional[str] = None,
    source: str = "web",
) -> None:
    """
    Combined analytics write: performs the `upsert_dashboard_user` + `log_user_session`
    UPSERT/INSERT on a SINGLE pooled connection in one transaction, instead of
    acquiring two separate connections back-to-back.

    The original `upsert_dashboard_user` and `log_user_session` are preserved so
    any other call site keeps working unchanged.
    """
    if not user_id or not org_id or not db_id:
        return
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO dashboard_analytics_users (user_id, org_id, email, name, first_seen, last_seen)
                VALUES (%s, %s, %s, %s, now(), now())
                ON CONFLICT (user_id, org_id) DO UPDATE
                    SET last_seen = now(),
                        email     = COALESCE(EXCLUDED.email, dashboard_analytics_users.email),
                        name      = COALESCE(EXCLUDED.name,  dashboard_analytics_users.name)
                """,
                (user_id, org_id, email, name),
            )
            cur.execute(
                """
                INSERT INTO dashboard_analytics_sessions (user_id, org_id, db_id, session_at, source)
                VALUES (%s, %s, %s, now(), %s)
                """,
                (user_id, org_id, db_id, source),
            )
    except Exception as e:
        logger.debug(f"dashboard_store.record_dashboard_view swallowed: {e}")


def delete_component_events(org_id: str, db_id: str) -> None:
    """Delete all component execution events for this db."""
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                "DELETE FROM dashboard_component_events WHERE org_id = %s AND db_id = %s",
                (org_id, db_id),
            )
        logger.info(f"dashboard_store: deleted component events for org={org_id} db={db_id}")
    except Exception as e:
        logger.error(f"dashboard_store.delete_component_events failed — {e}")


def delete_all_dashboard_data(org_id: str, db_id: str) -> None:
    """Delete every dashboard-related system record for this db (rendered cache, LLM plan, telemetry)."""
    delete_dashboard(org_id, db_id)
    delete_llm_config(org_id, db_id)
    delete_component_events(org_id, db_id)


def upsert_dashboard_user(
    user_id: str,
    org_id: str,
    email: Optional[str] = None,
    name: Optional[str] = None,
) -> None:
    """Insert or touch last_seen for a user who has accessed a dashboard."""
    if not user_id or not org_id:
        return
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO dashboard_analytics_users (user_id, org_id, email, name, first_seen, last_seen)
                VALUES (%s, %s, %s, %s, now(), now())
                ON CONFLICT (user_id, org_id) DO UPDATE
                    SET last_seen = now(),
                        email     = COALESCE(EXCLUDED.email, dashboard_analytics_users.email),
                        name      = COALESCE(EXCLUDED.name,  dashboard_analytics_users.name)
                """,
                (user_id, org_id, email, name),
            )
    except Exception as e:
        logger.debug(f"dashboard_store.upsert_dashboard_user swallowed: {e}")


def log_user_session(
    user_id: str,
    org_id: str,
    db_id: str,
    source: str = "web",
) -> None:
    """Record a dashboard view session for analytics."""
    if not user_id or not org_id or not db_id:
        return
    try:
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO dashboard_analytics_sessions (user_id, org_id, db_id, session_at, source)
                VALUES (%s, %s, %s, now(), %s)
                """,
                (user_id, org_id, db_id, source),
            )
    except Exception as e:
        logger.debug(f"dashboard_store.log_user_session swallowed: {e}")


def get_dashboard_status(org_id: str, db_id: str) -> Dict[str, Any]:
    """Return whether a fresh cached dashboard exists for this db."""
    try:
        with db_cursor() as cur:
            cur.execute(
                "SELECT generated_at FROM dashboard_configs WHERE org_id = %s AND db_id = %s",
                (org_id, db_id),
            )
            row = cur.fetchone()
        if not row or not row[0]:
            return {"cached": False}

        generated_at = row[0]
        age = datetime.now(timezone.utc) - generated_at.replace(tzinfo=timezone.utc)
        is_fresh = age <= timedelta(hours=CACHE_TTL_HOURS)
        return {
            "cached": is_fresh,
            "generated_at": generated_at.isoformat(),
            "age_minutes": int(age.total_seconds() / 60),
        }
    except Exception as e:
        logger.error(f"dashboard_store.get_dashboard_status failed — {e}")
        return {"cached": False}
