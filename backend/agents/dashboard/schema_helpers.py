"""
schema_helpers.py
=================
Schema introspection utilities used by the dashboard executor.

  get_schema_tables        — fetch indexed table metadata from the vector store
  fetch_sample_rows        — dialect-aware first/last N rows from a table
  collect_column_stats     — per-column statistics (min, max, avg, cardinality …)
  collect_temporal_coverage — date range + month/year counts for date columns
  compute_schema_fingerprint — stable MD5 hash of the schema shape
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Callable, Dict, List, Optional

from tools.sql_execution_tool import SQLExecutionTool
from utils.logger import logger


# ---------------------------------------------------------------------------
# Identifier helpers
# ---------------------------------------------------------------------------

def _sanitize_ident(name: str) -> str:
    return re.sub(r'[`"\';\\]', "", name)


def _qualify_table(table_name: str, schema_name: str, db_type: str) -> str:
    t = _sanitize_ident(table_name)
    s = _sanitize_ident(schema_name) if schema_name else ""
    if db_type == "mysql":
        return f"`{s}`.`{t}`" if s else f"`{t}`"
    elif db_type == "sqlite":
        return f'"{t}"'
    else:  # postgresql, oracledb
        return f'"{s}"."{t}"' if s else f'"{t}"'


# ---------------------------------------------------------------------------
# Vector-store table listing
# ---------------------------------------------------------------------------

def get_schema_tables(org_id: str, db_id: str, vector_store) -> list:
    """Fetch all indexed table metadata dicts for this org + db from the vector store."""
    data = vector_store.get_all_indexed_tables(org_id=org_id, db_id=db_id)
    metadatas = data.get("metadatas", []) if data else []
    tables = []
    for meta in metadatas:
        try:
            table_details = json.loads(meta.get("json_data", "{}"))
            if table_details and table_details.get("table_name"):
                tables.append(table_details)
        except Exception:
            pass
    return tables


# ---------------------------------------------------------------------------
# Sample rows
# ---------------------------------------------------------------------------

_SAMPLE_FIRST_TMPL: Dict[str, str] = {
    "postgresql": "SELECT * FROM {table} ORDER BY {order_col} ASC LIMIT {n}",
    "mysql":      "SELECT * FROM {table} ORDER BY {order_col} ASC LIMIT {n}",
    "sqlite":     "SELECT * FROM {table} ORDER BY {order_col} ASC LIMIT {n}",
    "oracledb":   "SELECT * FROM (SELECT * FROM {table} ORDER BY {order_col} ASC) WHERE ROWNUM <= {n}",
}

_SAMPLE_FIRST_TMPL_NO_ORDER: Dict[str, str] = {
    "postgresql": "SELECT * FROM {table} LIMIT {n}",
    "mysql":      "SELECT * FROM {table} LIMIT {n}",
    "sqlite":     "SELECT * FROM {table} LIMIT {n}",
    "oracledb":   "SELECT * FROM {table} FETCH FIRST {n} ROWS ONLY",
}

_SAMPLE_LAST_TMPL: Dict[str, str] = {
    "postgresql": "SELECT * FROM (SELECT * FROM {table} ORDER BY {pk} DESC LIMIT {n}) _sub ORDER BY {pk} ASC",
    "mysql":      "SELECT * FROM (SELECT * FROM {table} ORDER BY {pk} DESC LIMIT {n}) _sub ORDER BY {pk} ASC",
    "sqlite":     "SELECT * FROM (SELECT * FROM {table} ORDER BY {pk} DESC LIMIT {n}) ORDER BY {pk} ASC",
    "oracledb":   "SELECT * FROM (SELECT * FROM {table} ORDER BY {pk} DESC FETCH FIRST {n} ROWS ONLY) ORDER BY {pk} ASC",
}


def fetch_sample_rows(
    table_name: str,
    schema_name: str,
    db_id: str,
    db_type: str = "postgresql",
    n: int = 4,
    columns: Optional[List[Dict]] = None,
    cm_get_connection: Optional[Callable] = None,
    cm_release_connection: Optional[Callable] = None,
) -> dict:
    """
    Fetch first n and last n rows from a table using dialect-aware SQL.
    Returns {"first": [...], "last": [...]}.
    """
    sql_tool = SQLExecutionTool()

    def _run(sql: str) -> list:
        try:
            return sql_tool.run(
                sql,
                lambda: cm_get_connection(db_id),
                lambda conn: cm_release_connection(db_id, conn),
            )
        except Exception as e:
            logger.warning(f"fetch_sample_rows failed '{sql[:120]}' — {e}")
            return []

    qualified = _qualify_table(table_name, schema_name, db_type)

    order_col = None
    if columns:
        for c in columns:
            if c.get("is_pk") and c.get("name"):
                order_col = c["name"]
                break
        if not order_col:
            for c in columns:
                if c.get("name") and any(
                    kw in c.get("type", "").upper()
                    for kw in ("DATE", "TIME", "STAMP")
                ):
                    order_col = c["name"]
                    break

    if order_col:
        quoted_order = f"`{order_col}`" if db_type == "mysql" else f'"{order_col}"'
        first_tmpl = _SAMPLE_FIRST_TMPL.get(db_type, _SAMPLE_FIRST_TMPL["postgresql"])
        first_rows = _run(first_tmpl.format(table=qualified, order_col=quoted_order, n=n))
    else:
        first_tmpl = _SAMPLE_FIRST_TMPL_NO_ORDER.get(db_type, _SAMPLE_FIRST_TMPL_NO_ORDER["postgresql"])
        first_rows = _run(first_tmpl.format(table=qualified, n=n))

    last_rows: list = []
    pk_col = next(
        (c.get("name") for c in (columns or []) if c.get("is_pk") and c.get("name")),
        None,
    )
    if not pk_col:
        pk_col = next(
            (
                c.get("name")
                for c in (columns or [])
                if c.get("name") and any(
                    kw in c.get("type", "").upper()
                    for kw in ("DATE", "TIME", "STAMP")
                )
            ),
            None,
        )
    if pk_col and first_rows:
        quoted_pk = f"`{pk_col}`" if db_type == "mysql" else f'"{pk_col}"'
        last_tmpl = _SAMPLE_LAST_TMPL.get(db_type, _SAMPLE_LAST_TMPL["postgresql"])
        last_rows = _run(last_tmpl.format(table=qualified, pk=quoted_pk, n=n))

    return {"first": first_rows, "last": last_rows}


# ---------------------------------------------------------------------------
# Column statistics
# ---------------------------------------------------------------------------

def collect_column_stats(
    table_name: str,
    schema_name: str,
    db_id: str,
    db_type: str,
    columns: List[Dict],
    cm_get_connection: Optional[Callable] = None,
    cm_release_connection: Optional[Callable] = None,
) -> Dict[str, Dict]:
    """
    Collect per-column statistics (min, max, avg, null%, cardinality).
    Returns dict keyed by column name; always includes "__table__" with total_rows.
    Any per-column failure is swallowed — that column simply gets no stats.
    """
    sql_tool = SQLExecutionTool()
    qualified = _qualify_table(table_name, schema_name, db_type)
    stats: Dict[str, Dict] = {}

    def _run(sql: str) -> list:
        try:
            return sql_tool.run(
                sql,
                lambda: cm_get_connection(db_id),
                lambda conn: cm_release_connection(db_id, conn),
            )
        except Exception as e:
            logger.debug(f"collect_column_stats query failed: {e}")
            return []

    try:
        rows = _run(f"SELECT COUNT(*) AS total_rows FROM {qualified}")
        total_rows = int(rows[0].get("total_rows", 0)) if rows else 0
    except Exception:
        total_rows = 0

    stats["__table__"] = {"total_rows": total_rows}

    for col in columns:
        col_name = col.get("name", "")
        col_type = col.get("type", "").upper()
        if not col_name:
            continue

        qcol = f"`{col_name}`" if db_type == "mysql" else f'"{col_name}"'
        col_stats: Dict = {}

        is_numeric = any(t in col_type for t in (
            "INT", "FLOAT", "DECIMAL", "NUMERIC", "DOUBLE", "REAL", "MONEY",
            "NUMBER", "BIGINT", "SMALLINT", "TINYINT"
        ))
        is_text = any(t in col_type for t in (
            "VARCHAR", "TEXT", "CHAR", "ENUM", "NVARCHAR", "STRING"
        ))
        is_date = any(t in col_type for t in ("DATE", "TIME", "STAMP"))

        if is_numeric:
            if db_type == "postgresql":
                null_expr = f"ROUND(SUM(CASE WHEN {qcol} IS NULL THEN 1.0 ELSE 0 END) / NULLIF(COUNT(*), 0) * 100, 1)"
                min_expr  = f"ROUND(MIN({qcol})::NUMERIC, 2)"
                max_expr  = f"ROUND(MAX({qcol})::NUMERIC, 2)"
                avg_expr  = f"ROUND(AVG({qcol})::NUMERIC, 2)"
            else:
                null_expr = f"ROUND(SUM(CASE WHEN {qcol} IS NULL THEN 1.0 ELSE 0 END) / NULLIF(COUNT(*), 0) * 100, 1)"
                min_expr  = f"ROUND(MIN({qcol}), 2)"
                max_expr  = f"ROUND(MAX({qcol}), 2)"
                avg_expr  = f"ROUND(AVG({qcol}), 2)"

            neg_count_expr = f"SUM(CASE WHEN {qcol} < 0 THEN 1 ELSE 0 END)"
            sql = (
                f"SELECT {null_expr} AS null_pct, "
                f"{min_expr} AS min_val, "
                f"{max_expr} AS max_val, "
                f"{avg_expr} AS avg_val, "
                f"{neg_count_expr} AS negative_count "
                f"FROM {qualified}"
            )
            rows = _run(sql)
            if rows:
                r = rows[0]
                neg_count = int(r.get("negative_count") or 0)
                col_stats = {
                    "null_pct":       float(r.get("null_pct") or 0),
                    "min_val":        r.get("min_val"),
                    "max_val":        r.get("max_val"),
                    "avg_val":        r.get("avg_val"),
                    "negative_count": neg_count,
                    "has_negatives":  neg_count > 0,
                    "total_rows":     total_rows,
                }

        elif is_text or is_date:
            rows = _run(f"SELECT COUNT(DISTINCT {qcol}) AS cardinality FROM {qualified}")
            if rows:
                cardinality = int(rows[0].get("cardinality") or 0)
                col_stats = {
                    "cardinality":   cardinality,
                    "is_flag":       cardinality == 2,
                    "group_by_safe": cardinality <= 20,
                }
                if cardinality <= 30:
                    val_rows = _run(
                        f"SELECT DISTINCT {qcol} AS val FROM {qualified} WHERE {qcol} IS NOT NULL"
                    )
                    if val_rows:
                        col_stats["distinct_values"] = [r.get("val") for r in val_rows]

        if col_stats:
            stats[col_name] = col_stats

    return stats


# ---------------------------------------------------------------------------
# Temporal coverage
# ---------------------------------------------------------------------------

def collect_temporal_coverage(
    table_name: str,
    schema_name: str,
    db_id: str,
    db_type: str,
    date_columns: List[str],
    cm_get_connection: Optional[Callable] = None,
    cm_release_connection: Optional[Callable] = None,
) -> Dict[str, Dict]:
    """
    For each date/timestamp column collect min, max, distinct months/years, and
    days since last record — so the LLM avoids growth KPIs on single-month data.
    """
    if not date_columns:
        return {}

    sql_tool = SQLExecutionTool()
    qualified = _qualify_table(table_name, schema_name, db_type)
    coverage: Dict[str, Dict] = {}

    def _run(sql: str) -> list:
        try:
            return sql_tool.run(
                sql,
                lambda: cm_get_connection(db_id),
                lambda conn: cm_release_connection(db_id, conn),
            )
        except Exception as e:
            logger.debug(f"collect_temporal_coverage failed: {e}")
            return []

    for col_name in date_columns:
        if db_type == "mysql":
            qcol       = f"`{col_name}`"
            month_expr = f"DATE_FORMAT({qcol}, '%Y-%m')"
            year_expr  = f"YEAR({qcol})"
            days_expr  = f"DATEDIFF(CURDATE(), MAX({qcol}))"
        elif db_type == "sqlite":
            qcol       = f'"{col_name}"'
            month_expr = f"strftime('%Y-%m', {qcol})"
            year_expr  = f"strftime('%Y', {qcol})"
            days_expr  = f"CAST(julianday('now') - julianday(MAX({qcol})) AS INTEGER)"
        elif db_type == "oracledb":
            qcol       = f'"{col_name}"'
            month_expr = f"TO_CHAR({qcol}, 'YYYY-MM')"
            year_expr  = f"TO_CHAR({qcol}, 'YYYY')"
            days_expr  = f"ROUND(SYSDATE - MAX({qcol}))"
        else:  # postgresql
            qcol       = f'"{col_name}"'
            month_expr = f"TO_CHAR({qcol}, 'YYYY-MM')"
            year_expr  = f"EXTRACT(YEAR FROM {qcol})::INT"
            days_expr  = f"EXTRACT(DAY FROM now() - MAX({qcol}))::INT"

        sql = (
            f"SELECT MIN({qcol}) AS min_date, "
            f"MAX({qcol}) AS max_date, "
            f"COUNT(DISTINCT {month_expr}) AS distinct_months, "
            f"COUNT(DISTINCT {year_expr}) AS distinct_years, "
            f"{days_expr} AS days_since_last "
            f"FROM {qualified} "
            f"WHERE {qcol} IS NOT NULL"
        )
        rows = _run(sql)
        if rows:
            r = rows[0]
            distinct_months = int(r.get("distinct_months") or 0)
            distinct_years  = int(r.get("distinct_years")  or 0)
            days_since_last = int(r.get("days_since_last") or 0)
            coverage[col_name] = {
                "min_date":           str(r.get("min_date", "")),
                "max_date":           str(r.get("max_date", "")),
                "distinct_months":    distinct_months,
                "distinct_years":     distinct_years,
                "days_since_last":    days_since_last,
                "growth_kpi_safe":    distinct_months >= 3,
                "monthly_chart_safe": distinct_months >= 3,
                "data_is_stale":      days_since_last > 90,
            }

    return coverage


# ---------------------------------------------------------------------------
# Schema fingerprint
# ---------------------------------------------------------------------------

def compute_schema_fingerprint(tables: List[Dict]) -> str:
    """
    Stable MD5 fingerprint of the schema shape (table names + column names + types).
    Schema change → new fingerprint → LLM is re-called.
    Data-only change → same fingerprint → LLM config is reused from cache.
    """
    summary = sorted(
        (
            t.get("table_name", ""),
            sorted(
                (c.get("name", ""), c.get("type", ""))
                for c in t.get("columns", [])
            ),
        )
        for t in tables
    )
    return hashlib.md5(json.dumps(summary, sort_keys=True).encode()).hexdigest()
