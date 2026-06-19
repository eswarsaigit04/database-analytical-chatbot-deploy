"""
dashboard/sql_helpers.py
========================
SQL utility functions: sanitisation, static fixes, period injection,
schema fingerprinting, date-bucket granularity rewriting.

SQL repair is handled by SQLGeneratorAgent (chatbot error-injection method)
in executor.py — no separate LLM repair functions live here.
"""

import hashlib
import json
import re
from datetime import datetime, timedelta
from typing import Dict

from utils.logger import logger


# ---------------------------------------------------------------------------
# PostgreSQL ROUND() cast
# ---------------------------------------------------------------------------

def _sanitize_pg_round(sql: str) -> str:
    """
    PostgreSQL has no ROUND(double precision, integer) overload.
    Rewrite ROUND(<expr>, <digits>) → ROUND((<expr>)::NUMERIC, <digits>)
    """
    def _add_cast(m: re.Match) -> str:
        inner, digits = m.group(1).strip(), m.group(2)
        if "::numeric" in inner.lower():
            return m.group(0)
        return f"ROUND(({inner})::NUMERIC, {digits})"

    return re.sub(
        r"\bROUND\s*\((.+?),\s*(\d+)\s*\)",
        _add_cast,
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )


# ---------------------------------------------------------------------------
# LIMIT / FETCH / OFFSET / TOP stripper
# ---------------------------------------------------------------------------

_LIMIT_RE = re.compile(
    r"\bLIMIT\s+\d+\b"
    r"|\bFETCH\s+FIRST\s+\d+\s+ROWS?\s+ONLY\b"
    r"|\bOFFSET\s+\d+\b"
    r"|\bTOP\s+\d+\b",
    re.IGNORECASE,
)


def _strip_limits(sql: str, comp_id: str) -> str:
    """Remove any LIMIT/FETCH/OFFSET/TOP clause emitted by the LLM."""
    cleaned = _LIMIT_RE.sub("", sql).strip().rstrip(";").strip()
    if cleaned != sql.strip().rstrip(";").strip():
        logger.warning(f"[sql-validate] id={comp_id} stripped LIMIT/FETCH/OFFSET/TOP from SQL")
    return cleaned


# ---------------------------------------------------------------------------
# NULLIF missing-arg static fixer
# ---------------------------------------------------------------------------

def _fix_nullif(sql: str) -> str:
    """
    Fix NULLIF(expr) with a missing second argument → NULLIF(expr, 0).
    PostgreSQL requires exactly 2 args; LLMs occasionally omit the second.
    """
    def _replace(m: re.Match) -> str:
        inner = m.group(1).strip()
        depth = 0
        for ch in inner:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "," and depth == 0:
                return m.group(0)  # already has second arg
        return f"NULLIF({inner}, 0)"

    return re.sub(r"\bNULLIF\s*\(([^)]+)\)", _replace, sql, flags=re.IGNORECASE)


# ---------------------------------------------------------------------------
# Schema fingerprint
# ---------------------------------------------------------------------------

def _compute_schema_fingerprint(tables: list) -> str:
    """
    Stable MD5 fingerprint of the schema shape (table names + column names + types).
    Same schema → same fingerprint → LLM config can be reused.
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


# ---------------------------------------------------------------------------
# Period WHERE injection
# ---------------------------------------------------------------------------

_PERIOD_SQL_CUTOFFS: Dict[str, any] = {
    "1m": lambda: datetime.utcnow() - timedelta(days=30),
    "1y": lambda: datetime.utcnow() - timedelta(days=365),
}


def _inject_period_where(sql: str, time_col: str, period: str, db_type: str) -> str:
    """
    Wrap the entire SQL as a subquery and add a time-period WHERE filter.
    Safe for CTEs, nested SELECTs, and JOINs.
    """
    if period not in _PERIOD_SQL_CUTOFFS or not time_col:
        return sql

    cutoff = _PERIOD_SQL_CUTOFFS[period]()
    cutoff_str = cutoff.strftime("%Y-%m-%d")

    if db_type == "mysql":
        col_expr = f"`{time_col}` >= '{cutoff_str}'"
    elif db_type == "oracledb":
        col_expr = f'"{time_col}" >= DATE \'{cutoff_str}\''
    else:
        col_expr = f'"{time_col}" >= \'{cutoff_str}\''

    stripped = sql.strip().rstrip(";")
    return f"SELECT * FROM ({stripped}) _period_sub WHERE {col_expr}"


# ---------------------------------------------------------------------------
# SQLAlchemy URL builder
# ---------------------------------------------------------------------------

def _build_sqlalchemy_url(cfg: dict) -> str:
    from urllib.parse import quote_plus
    db_type  = cfg.get("db_type", "postgresql")
    host     = cfg.get("host", "localhost")
    port     = cfg.get("port", 5432)
    database = cfg.get("database", "")
    usr = quote_plus(str(cfg.get("username", "")))
    pw  = quote_plus(str(cfg.get("password", "")))
    if db_type == "postgresql":
        ssl = "?sslmode=require" if cfg.get("ssl_mode") else ""
        return f"postgresql+psycopg2://{usr}:{pw}@{host}:{port}/{database}{ssl}"
    elif db_type == "mysql":
        return f"mysql+mysqlconnector://{usr}:{pw}@{host}:{port}/{database}"
    elif db_type == "sqlite":
        return f"sqlite:///{database}"
    elif db_type == "oracledb":
        return f"oracle+cx_oracle://{usr}:{pw}@{host}:{port}/{database}"
    return f"postgresql+psycopg2://{usr}:{pw}@{host}:{port}/{database}"


# ---------------------------------------------------------------------------
# Date-bucket granularity rewriter
# ---------------------------------------------------------------------------

_REBUCKET_PG = {"day": "day", "week": "week", "month": "month", "quarter": "quarter", "year": "year"}
_REBUCKET_MYSQL = {
    "day":     "DATE_FORMAT({col}, '%Y-%m-%d')",
    "week":    "DATE_FORMAT({col}, '%Y-%W')",
    "month":   "DATE_FORMAT({col}, '%Y-%m')",
    "quarter": "CONCAT(YEAR({col}),'-Q',QUARTER({col}))",
    "year":    "YEAR({col})",
}
_REBUCKET_SQLITE = {
    "day":     "strftime('%Y-%m-%d', {col})",
    "week":    "strftime('%Y-%W', {col})",
    "month":   "strftime('%Y-%m', {col})",
    "quarter": "(strftime('%Y', {col}) || '-Q' || ((CAST(strftime('%m', {col}) AS INTEGER) - 1) / 3 + 1))",
    "year":    "strftime('%Y', {col})",
}
_REBUCKET_ORACLE = {
    "day": "TRUNC({col}, 'DD')", "week": "TRUNC({col}, 'IW')",
    "month": "TRUNC({col}, 'MM')", "quarter": "TRUNC({col}, 'Q')", "year": "TRUNC({col}, 'YYYY')",
}

VALID_GRANULARITIES = {"day", "week", "month", "quarter", "year"}


def _rebucket_sql(sql: str, time_col: str, granularity: str, db_type: str) -> str:
    """
    Replace the date-bucketing granularity in SQL for the given time_column.
    Handles both direct SQL and CTE patterns. Preserves all aliases.
    """
    if not time_col or granularity not in VALID_GRANULARITIES:
        return sql

    if db_type == "mysql":
        col_pat = rf'(?:`{re.escape(time_col)}`|{re.escape(time_col)})'
    else:
        col_pat = rf'(?:"{re.escape(time_col)}"|{re.escape(time_col)})'

    if db_type == "postgresql":
        gran = _REBUCKET_PG.get(granularity, "month")
        pattern = (
            rf'DATE_TRUNC\s*\(\s*\'[^\']+\'\s*,\s*{col_pat}\s*\)'
            r'(?:::[A-Za-z]+(?:\s+[A-Za-z]+)?)?'
        )
        return re.sub(pattern, f"DATE_TRUNC('{gran}', {time_col})::DATE", sql, flags=re.IGNORECASE)

    elif db_type == "mysql":
        template = _REBUCKET_MYSQL.get(granularity, _REBUCKET_MYSQL["month"])
        new_expr = template.replace("{col}", f"`{time_col}`")
        sql = re.sub(
            rf'DATE_FORMAT\s*\(\s*{col_pat}\s*,\s*\'[^\']*\'\s*\)',
            new_expr, sql, flags=re.IGNORECASE,
        )
        sql = re.sub(
            rf'CONCAT\s*\(\s*YEAR\s*\(\s*{col_pat}\s*\)\s*,\s*\'-Q\'\s*,\s*QUARTER\s*\(\s*{col_pat}\s*\)\s*\)',
            new_expr, sql, flags=re.IGNORECASE,
        )
        sql = re.sub(rf'YEAR\s*\(\s*{col_pat}\s*\)', new_expr, sql, flags=re.IGNORECASE)
        return sql

    elif db_type == "sqlite":
        template = _REBUCKET_SQLITE.get(granularity, _REBUCKET_SQLITE["month"])
        new_expr = template.replace("{col}", time_col)
        sql = re.sub(
            rf'strftime\s*\(\s*\'[^\']+\'\s*,\s*{col_pat}\s*\)',
            new_expr, sql, flags=re.IGNORECASE,
        )
        # Quarter pattern: strftime('%Y', col) || '-Q' || ((CAST(strftime('%m', col) AS INTEGER) - 1) / 3 + 1)
        # Use [\s\S] instead of [^)]+ so nested parens inside strftime('%m', col) don't break the match.
        sql = re.sub(
            rf'\(\s*strftime\s*\(\s*\'%Y\'\s*,\s*{col_pat}\s*\)\s*\|\|\s*\'-Q\'\s*\|\|'
            rf'\s*\([\s\S]*?\)\s*\)',
            new_expr, sql, flags=re.IGNORECASE | re.DOTALL,
        )
        return sql

    elif db_type == "oracledb":
        template = _REBUCKET_ORACLE.get(granularity, _REBUCKET_ORACLE["month"])
        new_expr = template.replace("{col}", time_col)
        return re.sub(
            rf'TRUNC\s*\(\s*{col_pat}\s*,\s*\'[^\']+\'\s*\)',
            new_expr, sql, flags=re.IGNORECASE,
        )

    return sql
