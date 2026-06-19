"""
services/schema_config_builder.py
===================================
Translates indexed schema metadata → preprocessor cleaning_config.

The produced config is consumed by preprocess_dataframe() in
services/preprocessor.py. By feeding the preprocessor ground-truth
schema knowledge (PK status, categorical values, numeric bounds) we
replace heuristic guessing with facts from the DB itself.

Entry points
------------
    schema_to_cleaning_config(table_schemas)      → dict
    write_cleaning_config(table_schemas, org_id, db_id) → None
    load_cleaning_config(org_id, db_id)           → dict

Storage path
------------
    storage/cleaning_configs/{org_id}/{db_id}.json

Rules produced per column
-------------------------
    is_pk=True or foreign_key_table set
        → col override: numeric_impute_strategy="skip"
          Never impute PK/FK columns — they are identifiers.

    is_categorical=True and 1 ≤ len(unique_values) ≤ 100
        → custom rule: allowed_values / action=flag
          Rows with values outside the known set get a
          {col}_invalid_value=1 marker column. Non-destructive:
          real data is preserved, violations surface in quality report.
          (We flag rather than drop because unique_values is a snapshot
          from the last sync — new valid values added after sync must
          not be silently deleted from charts.)

    nullable=False and not PK
        → custom rule: not_null / warn
          Warns in the quality report; zero data mutation.

    column_stats.min_val >= 0 and max_val present
        → custom rule: range / action=clip
          Clips the column to its historical [min, max] bounds.
          Only applied when min_val >= 0 to avoid wrongly clipping
          legitimately signed columns (profit/loss/delta/growth).
          Never applied to PK/FK columns.
"""

import json
from pathlib import Path
from typing import Any, Dict, List

from utils.logger import logger
from storage.schema_manager import get_db_connection, release_db_connection


# Filesystem path kept only for one-time migration reads of pre-existing configs.
_CONFIG_DIR = Path("storage") / "cleaning_configs"


def _ensure_table() -> None:
    """Create cleaning_configs table if it doesn't exist."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS cleaning_configs (
                org_id     TEXT NOT NULL,
                db_id      TEXT NOT NULL,
                config     JSONB NOT NULL DEFAULT '{}',
                updated_at TIMESTAMPTZ DEFAULT now(),
                PRIMARY KEY (org_id, db_id)
            )
        """)
        conn.commit()
        cur.close()
    except Exception as e:
        logger.warning(f"[schema_config_builder] Could not ensure table: {e}")
        if conn:
            try: conn.rollback()
            except Exception: pass
    finally:
        if conn:
            release_db_connection(conn)


# ---------------------------------------------------------------------------
# Translator
# ---------------------------------------------------------------------------

def schema_to_cleaning_config(table_schemas: List[Dict]) -> Dict[str, Any]:
    """
    Convert enriched table metadata dicts (MetadataPipeline output) into
    a cleaning_config dict that preprocess_dataframe() understands.

    Parameters
    ----------
    table_schemas : list of table metadata dicts, each matching the
                    canonical format from storage/schema_setup.py.

    Returns
    -------
    {
        "columns"     : {col_name: {per-column overrides}},
        "custom_rules": [{type, column, action, ...}]
    }
    """
    col_overrides: Dict[str, Dict] = {}
    custom_rules:  List[Dict]      = []

    for table in table_schemas:
        cols      = table.get("columns", [])
        col_stats = table.get("column_stats", {})

        for col in cols:
            name = col.get("name", "")
            if not name:
                continue

            is_pk        = col.get("is_pk", False)
            fk_table     = col.get("foreign_key_table")
            is_cat       = col.get("is_categorical", False)
            unique_vals  = col.get("unique_values", [])
            nullable     = col.get("nullable", True)
            is_id_col    = is_pk or bool(fk_table)

            # ── PK / FK → skip imputation ─────────────────────────────────
            if is_id_col:
                col_overrides[name] = {"numeric_impute_strategy": "skip"}

            # ── Categorical with known values → allowed_values flag ───────
            if is_cat and 1 <= len(unique_vals) <= 100:
                custom_rules.append({
                    "type"  : "allowed_values",
                    "column": name,
                    "values": [str(v) for v in unique_vals],
                    "action": "flag",
                })

            # ── NOT NULL → warn on unexpected nulls ───────────────────────
            if not nullable and not is_id_col:
                custom_rules.append({
                    "type"  : "not_null",
                    "column": name,
                })

            # ── Numeric bounds → range clip ───────────────────────────────
            if not is_id_col:
                stats   = col_stats.get(name, {})
                min_val = stats.get("min_val")
                max_val = stats.get("max_val")
                if (
                    min_val is not None
                    and max_val is not None
                    and float(min_val) >= 0
                    and float(max_val) > float(min_val)
                ):
                    custom_rules.append({
                        "type"  : "range",
                        "column": name,
                        "min"   : float(min_val),
                        "max"   : float(max_val),
                        "action": "clip",
                    })

    logger.debug(
        f"[schema_config_builder] Built config: "
        f"{len(custom_rules)} rules, {len(col_overrides)} col overrides"
    )
    return {
        "columns"     : col_overrides,
        "custom_rules": custom_rules,
    }


# ---------------------------------------------------------------------------
# Disk I/O
# ---------------------------------------------------------------------------

def write_cleaning_config(
    table_schemas: List[Dict],
    org_id: str,
    db_id: str,
) -> None:
    """Build and persist the cleaning config for one org+db pair (PostgreSQL)."""
    config = schema_to_cleaning_config(table_schemas)
    conn = None
    try:
        _ensure_table()
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO cleaning_configs (org_id, db_id, config, updated_at)
            VALUES (%s, %s, %s, now())
            ON CONFLICT (org_id, db_id) DO UPDATE
                SET config = EXCLUDED.config, updated_at = now()
        """, (org_id, db_id, json.dumps(config)))
        conn.commit()
        cur.close()
        logger.info(
            f"[schema_config_builder] Saved cleaning config to DB "
            f"org={org_id} db={db_id} "
            f"({len(config['custom_rules'])} rules, {len(config['columns'])} col overrides)"
        )
    except Exception as e:
        logger.warning(f"[schema_config_builder] Failed to write config org={org_id} db={db_id}: {e}")
        if conn:
            try: conn.rollback()
            except Exception: pass
    finally:
        if conn:
            release_db_connection(conn)


def load_cleaning_config(org_id: str, db_id: str) -> Dict[str, Any]:
    """
    Load cleaning config from PostgreSQL.
    Falls back to legacy filesystem path for one-time migration of pre-existing configs.
    Returns {} if neither source has a config — preprocessor falls back to its defaults.
    """
    conn = None
    try:
        _ensure_table()
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "SELECT config FROM cleaning_configs WHERE org_id = %s AND db_id = %s",
            (org_id, db_id),
        )
        row = cur.fetchone()
        cur.close()
        if row:
            return row[0] if isinstance(row[0], dict) else json.loads(row[0])
    except Exception as e:
        logger.warning(f"[schema_config_builder] DB load failed org={org_id} db={db_id}: {e}")
    finally:
        if conn:
            release_db_connection(conn)

    # Filesystem fallback — migrate existing config to DB on first read
    path = _CONFIG_DIR / org_id / f"{db_id}.json"
    if path.exists():
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
            logger.info(f"[schema_config_builder] Migrating filesystem config to DB org={org_id} db={db_id}")
            _write_config_to_db(org_id, db_id, config)
            return config
        except Exception as e:
            logger.warning(f"[schema_config_builder] Filesystem fallback failed org={org_id} db={db_id}: {e}")

    return {}


def _write_config_to_db(org_id: str, db_id: str, config: Dict[str, Any]) -> None:
    """Internal helper — write a pre-built config dict directly to DB (used for migration)."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO cleaning_configs (org_id, db_id, config, updated_at)
            VALUES (%s, %s, %s, now())
            ON CONFLICT (org_id, db_id) DO UPDATE
                SET config = EXCLUDED.config, updated_at = now()
        """, (org_id, db_id, json.dumps(config)))
        conn.commit()
        cur.close()
    except Exception as e:
        logger.warning(f"[schema_config_builder] Migration write failed org={org_id} db={db_id}: {e}")
        if conn:
            try: conn.rollback()
            except Exception: pass
    finally:
        if conn:
            release_db_connection(conn)
