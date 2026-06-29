"""
dashboard_store.py
==================
Persistent storage for AI-generated dashboard configurations.

Table: dashboard_llm_configs
  - Keyed by (org_id, db_id, schema_fingerprint).
  - `llm_config`          JSONB — full LLM-generated plan (chart types, keys, initial SQL).
  - `verified_components` JSONB — per-component map of execution-verified SQL + error state.
    Populated after the first successful pipeline run. SQL is re-executed on every load;
    only the query strings are persisted, never rendered HTML or row data.
"""

from __future__ import annotations

import json
import traceback
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

import psycopg2.extras

from storage.schema_manager import db_cursor
from utils.logger import logger

# Single table for the LLM plan + execution-verified SQL.
# Invalidated by schema fingerprint mismatch (schema change) or 7-day soft TTL.
_DDL_LLM = """
CREATE TABLE IF NOT EXISTS dashboard_llm_configs (
    id                   SERIAL PRIMARY KEY,
    org_id               TEXT NOT NULL,
    db_id                TEXT NOT NULL,
    user_id              TEXT NOT NULL DEFAULT '',
    schema_fingerprint   TEXT NOT NULL,
    title                TEXT,
    llm_config           JSONB,
    verified_components  JSONB,
    generated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_llm_config_org_db_user UNIQUE (org_id, db_id, user_id)
);
"""

# Migrations — safe to run on every startup (IF NOT EXISTS / no-op)
_DDL_MIGRATE_LLM = """
ALTER TABLE dashboard_llm_configs ADD COLUMN IF NOT EXISTS verified_components JSONB;
"""

# Per-user scoping migration: backfill NULL user_ids, drop org+db-only constraint,
# create per-user unique index. Each statement is idempotent.
_DDL_MIGRATE_USER_SCOPE = [
    "UPDATE dashboard_llm_configs SET user_id = '' WHERE user_id IS NULL",
    "ALTER TABLE dashboard_llm_configs DROP CONSTRAINT IF EXISTS uq_llm_config_org_db",
    (
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_llm_config_org_db_user "
        "ON dashboard_llm_configs (org_id, db_id, user_id)"
    ),
]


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
            cur.execute(_DDL_LLM)
            cur.execute(_DDL_MIGRATE_LLM)
            for stmt in _DDL_MIGRATE_USER_SCOPE:
                cur.execute(stmt)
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


def get_dashboard(org_id: str, db_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    Return dashboard components reconstructed from dashboard_llm_configs.
    Returns None if no LLM config exists or verified_components has never been populated.
    No TTL — SQL is always re-executed on load; only the query strings are cached.
    Scoped to user_id so each user has their own isolated dashboard config.
    """
    try:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT title, llm_config, verified_components, generated_at
                FROM dashboard_llm_configs
                WHERE org_id = %s AND db_id = %s AND user_id = %s
                """,
                (org_id, db_id, user_id or ""),
            )
            row = cur.fetchone()
        if not row:
            return None

        title, llm_config, verified, generated_at = row

        # verified_components is None until the first pipeline execution completes
        if not verified:
            return None

        # Reconstruct components in executor format by merging:
        #   - plan metadata (keys, type, filter) from llm_config
        #   - execution-verified SQL + error from verified_components
        plan_components = (llm_config or {}).get("components", [])
        plan_by_id = {c.get("id"): c for c in plan_components if c.get("id")}

        components = []
        for comp_id, v in verified.items():
            plan = plan_by_id.get(comp_id, {})
            components.append({
                "id":              comp_id,
                "type":            plan.get("type", ""),
                "title":           plan.get("title", ""),
                "size":            plan.get("size", "medium"),
                "icon":            plan.get("icon"),
                "_sql":            v.get("_sql") or plan.get("sql", ""),
                "_x_key":          plan.get("x_key")     or plan.get("_x_key"),
                "_y_key":          plan.get("y_key")     or plan.get("_y_key"),
                "_label_key":      plan.get("label_key") or plan.get("_label_key"),
                "_value_key":      plan.get("value_key") or plan.get("_value_key"),
                "_format":         plan.get("format")    or plan.get("_format"),
                "_time_column":    plan.get("time_column") or plan.get("_time_column"),
                "_x_label":        plan.get("x_label")   or plan.get("_x_label"),
                "_y_label":        plan.get("y_label")   or plan.get("_y_label"),
                "x_label":         plan.get("x_label")   or plan.get("_x_label"),
                "y_label":         plan.get("y_label")   or plan.get("_y_label"),
                "filter":          plan.get("filter"),
                "error":           v.get("error"),
                "good_direction":  plan.get("good_direction"),
                "alert_threshold": plan.get("alert_threshold"),
                "kpi_format":      plan.get("format")    or plan.get("_format"),
            })

        logger.info(
            f"dashboard_store.get_dashboard: hit — {len(components)} components "
            f"for org={org_id} db={db_id}"
        )
        return {
            "title":        title or "Database Dashboard",
            "components":   components,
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
    """
    Persist execution-verified SQL + error state per component into
    dashboard_llm_configs.verified_components.
    Only _sql and error are stored — no rendered HTML, no row data.
    Also synchronizes component layout metadata back into llm_config
    so custom widgets persist across reloads.
    """
    try:
        verified_map = {
            comp["id"]: {"_sql": comp.get("_sql"), "error": comp.get("error")}
            for comp in (components or [])
            if comp.get("id")
        }
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                SELECT llm_config FROM dashboard_llm_configs
                WHERE org_id = %s AND db_id = %s AND user_id = %s
                """,
                (org_id, db_id, user_id or ""),
            )
            row = cur.fetchone()
            llm_config = row[0] if row else {}
            if not llm_config:
                llm_config = {"components": []}
            if "components" not in llm_config:
                llm_config["components"] = []

            # Sync component metadata into llm_config components
            new_plan_components = []
            for comp in (components or []):
                comp_id = comp.get("id")
                if not comp_id:
                    continue
                metadata = {
                    "id": comp_id,
                    "type": comp.get("type"),
                    "title": comp.get("title"),
                    "size": comp.get("size", "medium"),
                    "icon": comp.get("icon"),
                    "sql": comp.get("_sql") or comp.get("sql"),
                    "x_key": comp.get("_x_key") or comp.get("x_key") or comp.get("_label_key") or comp.get("label_key"),
                    "y_key": comp.get("_y_key") or comp.get("y_key") or comp.get("_value_key") or comp.get("value_key"),
                    "label_key": comp.get("_label_key") or comp.get("label_key") or comp.get("_x_key") or comp.get("x_key"),
                    "value_key": comp.get("_value_key") or comp.get("value_key") or comp.get("_y_key") or comp.get("y_key"),
                    "format": comp.get("kpi_format") or comp.get("_format") or comp.get("format"),
                    "time_column": comp.get("_time_column") or comp.get("time_column"),
                    "x_label": comp.get("x_label") or comp.get("_x_label"),
                    "y_label": comp.get("y_label") or comp.get("_y_label"),
                    "filter": comp.get("filter"),
                    "good_direction": comp.get("good_direction"),
                    "alert_threshold": comp.get("alert_threshold"),
                }
                new_plan_components.append(metadata)

            llm_config["components"] = new_plan_components

            cur.execute(
                """
                UPDATE dashboard_llm_configs
                SET verified_components = %s,
                    llm_config = %s,
                    title = COALESCE(%s, title)
                WHERE org_id = %s AND db_id = %s AND user_id = %s
                """,
                (_jsonb(verified_map), _jsonb(llm_config), title or None, org_id, db_id, user_id or ""),
            )
        logger.info(
            f"dashboard_store: saved verified_components ({len(verified_map)} components) "
            f"and updated llm_config for org={org_id} db={db_id} user={user_id}"
        )
    except Exception as e:
        logger.error(f"dashboard_store.save_dashboard failed — {e}")
        logger.error(traceback.format_exc())


def delete_dashboard(org_id: str, db_id: str, user_id: Optional[str] = None) -> None:
    """Clear verified_components to force SQL re-execution on next request. LLM plan is preserved.
    When user_id is provided the update is scoped to that user's row only."""
    try:
        with db_cursor(commit=True) as cur:
            if user_id:
                cur.execute(
                    "UPDATE dashboard_llm_configs SET verified_components = NULL "
                    "WHERE org_id = %s AND db_id = %s AND user_id = %s",
                    (org_id, db_id, user_id),
                )
            else:
                cur.execute(
                    "UPDATE dashboard_llm_configs SET verified_components = NULL "
                    "WHERE org_id = %s AND db_id = %s",
                    (org_id, db_id),
                )
        logger.info(f"dashboard_store: cleared verified_components for org={org_id} db={db_id} user={user_id}")
    except Exception as e:
        logger.error(f"dashboard_store.delete_dashboard failed — {e}")


def delete_llm_config(org_id: str, db_id: str, user_id: Optional[str] = None) -> None:
    """Delete cached LLM-generated dashboard plan to force full regeneration.
    When user_id is provided the delete is scoped to that user's row only."""
    try:
        with db_cursor(commit=True) as cur:
            if user_id:
                cur.execute(
                    "DELETE FROM dashboard_llm_configs WHERE org_id = %s AND db_id = %s AND user_id = %s",
                    (org_id, db_id, user_id),
                )
            else:
                cur.execute(
                    "DELETE FROM dashboard_llm_configs WHERE org_id = %s AND db_id = %s",
                    (org_id, db_id),
                )
        logger.info(f"dashboard_store: deleted LLM config for org={org_id} db={db_id} user={user_id}")
    except Exception as e:
        logger.error(f"dashboard_store.delete_llm_config failed — {e}")


def get_llm_config(
    org_id: str, db_id: str, schema_fingerprint: str, user_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Return the cached LLM-generated dashboard plan if the schema fingerprint matches.
    Returns None on fingerprint mismatch or any DB error.
    Scoped to user_id so each user has their own isolated plan.
    """
    try:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT schema_fingerprint, title, llm_config, generated_at
                FROM dashboard_llm_configs
                WHERE org_id = %s AND db_id = %s AND user_id = %s
                """,
                (org_id, db_id, user_id or ""),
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
                ON CONFLICT (org_id, db_id, user_id) DO UPDATE
                    SET schema_fingerprint = EXCLUDED.schema_fingerprint,
                        title              = EXCLUDED.title,
                        llm_config         = EXCLUDED.llm_config,
                        generated_at       = now()
                """,
                (org_id, db_id, user_id or "", schema_fingerprint, title or "Database Dashboard", _jsonb(llm_config)),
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


def delete_component_events(org_id: str, db_id: str, user_id: Optional[str] = None) -> None:
    """Delete component execution events. When user_id is provided, scoped to that user."""
    try:
        with db_cursor(commit=True) as cur:
            if user_id:
                cur.execute(
                    "DELETE FROM dashboard_component_events WHERE org_id = %s AND db_id = %s AND user_id = %s",
                    (org_id, db_id, user_id),
                )
            else:
                cur.execute(
                    "DELETE FROM dashboard_component_events WHERE org_id = %s AND db_id = %s",
                    (org_id, db_id),
                )
        logger.info(f"dashboard_store: deleted component events for org={org_id} db={db_id} user={user_id}")
    except Exception as e:
        logger.error(f"dashboard_store.delete_component_events failed — {e}")


def delete_all_dashboard_data(org_id: str, db_id: str, user_id: Optional[str] = None) -> None:
    """Delete every dashboard-related record for this org+db. When user_id is provided,
    only records owned by that user are deleted (verified_components, llm_config, events)."""
    delete_dashboard(org_id, db_id, user_id=user_id)
    delete_llm_config(org_id, db_id, user_id=user_id)
    delete_component_events(org_id, db_id, user_id=user_id)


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


def get_dashboard_status(org_id: str, db_id: str, user_id: Optional[str] = None) -> Dict[str, Any]:
    """Return whether a cached dashboard exists (verified_components populated) for this user."""
    try:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT generated_at, verified_components IS NOT NULL AS has_cache
                FROM dashboard_llm_configs
                WHERE org_id = %s AND db_id = %s AND user_id = %s
                """,
                (org_id, db_id, user_id or ""),
            )
            row = cur.fetchone()
        if not row or not row[1]:
            return {"cached": False}

        generated_at = row[0]
        age = datetime.now(timezone.utc) - generated_at.replace(tzinfo=timezone.utc)
        return {
            "cached": True,
            "generated_at": generated_at.isoformat() if generated_at else None,
            "age_minutes": int(age.total_seconds() / 60),
        }
    except Exception as e:
        logger.error(f"dashboard_store.get_dashboard_status failed — {e}")
        return {"cached": False}
