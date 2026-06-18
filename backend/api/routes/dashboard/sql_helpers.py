"""
dashboard/sql_helpers.py
========================
SQL utility functions: sanitisation, validation, period injection,
LLM-based SQL repair, LLM-based chart repair, schema fingerprinting,
date-bucket granularity rewriting.
"""

import hashlib
import json
import re
from datetime import datetime, timedelta
from typing import Dict, List

from utils.logger import logger

# Matches any leading/trailing markdown code-fence (```sql, ```python, ```, etc.)
_FENCE_RE = re.compile(r'^\s*```[a-z]*\s*|\s*```\s*$', re.IGNORECASE | re.MULTILINE)


def _strip_llm_fences(text: str) -> str:
    """
    Remove markdown code fences that LLMs sometimes wrap SQL in.

    Handles:
      ```sql\\nSELECT ...\\n```
      ```\\nSELECT ...\\n```
      ```SQL\\nSELECT ...
    Uses a regex split rather than str.strip(chars) — the latter strips
    individual characters from a set, not a substring, so it cannot reliably
    remove a multi-character fence prefix.
    """
    return _FENCE_RE.sub("", text).strip()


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
# Key alias checker
# ---------------------------------------------------------------------------

def _check_key_aliases(sql: str, comp: dict) -> List[str]:
    """
    Verify that every declared *_key alias appears in the SQL SELECT clause.
    Returns a list of warning messages (empty = all good).
    """
    errors = []
    comp_id   = comp.get("id", "unknown")
    comp_type = comp.get("type", "")

    if comp_type not in ("bar_chart", "line_chart", "donut_chart",
                         "scatter_chart", "histogram"):
        return errors

    for field in ("x_key", "y_key", "label_key", "value_key"):
        key = comp.get(field) or comp.get(f"_{field}")
        if not key:
            continue
        if not re.search(r"\b" + re.escape(key) + r"\b", sql, re.IGNORECASE):
            msg = f"id={comp_id} {field}='{key}' not found in SQL — alias mismatch"
            logger.warning(f"[sql-validate] {msg}")
            errors.append(msg)

    return errors


# ---------------------------------------------------------------------------
# Schema fetcher for second-attempt repairs
# ---------------------------------------------------------------------------

def _fetch_schema_text_for_repair(org_id: str, db_id: str) -> str:
    """
    Build a minimal schema block (table + column names + types) for use when a
    second repair attempt needs the real schema to resolve hallucinated names.
    """
    try:
        from .schema_helpers import _get_schema_tables
        tables = _get_schema_tables(org_id, db_id)
        if not tables:
            return ""
        lines = []
        for t in tables:
            name = t.get("table_name", "?")
            cols = [
                f"{c.get('name', '?')} ({c.get('type', '?')})"
                for c in t.get("columns", [])
            ]
            lines.append(f"Table: {name}\n  Columns: {', '.join(cols)}")
        return "\n".join(lines)
    except Exception as e:
        logger.warning(f"[repair] could not fetch schema for second repair: {e}")
        return ""


# ---------------------------------------------------------------------------
# LLM SQL repair
# ---------------------------------------------------------------------------

def _repair_sql(
    failed_sql: str,
    error_msg: str,
    comp: dict,
    db_type: str,
    schema_name: str,
    org_id: str = "",
    db_id: str = "",
) -> str:
    """
    LLM repair for a failed SQL query.

    Tries static fixers first (zero LLM cost). Falls back to LLM repair only
    when static fixes don't change the SQL.
    When org_id + db_id are supplied (second-attempt call), the real schema is
    fetched and included so the LLM can resolve hallucinated column/table names.
    Returns corrected SQL or "" if repair fails.
    """
    # Static fix pass — handle known LLM error patterns without an LLM call
    static_fixed = failed_sql
    if db_type == "postgresql":
        static_fixed = _sanitize_pg_round(static_fixed)
    static_fixed = _fix_nullif(static_fixed)
    if static_fixed != failed_sql:
        logger.info(f"[sql-repair] id={comp.get('id')} static fix applied (no LLM needed)")
        return static_fixed

    from agents.llm_calls.global_llm_call import call_global_llm
    from agents.llm_calls.llm_config import DASHBOARD_MODEL

    comp_type  = comp.get("type", "")
    comp_title = comp.get("title", "")
    keys_info  = ", ".join(
        f"{k}={comp.get(k)!r}"
        for k in ("value_key", "x_key", "y_key", "label_key")
        if comp.get(k)
    )
    intent = comp.get("intent", "")

    schema_block = ""
    if org_id and db_id:
        schema_text = _fetch_schema_text_for_repair(org_id, db_id)
        if schema_text:
            schema_block = f"\nDATABASE SCHEMA:\n{schema_text}\n"
            logger.info(f"[sql-repair] id={comp.get('id')} including schema in second repair attempt")

    from prompts.loader import load
    system_prompt = load("dashboard_prompts/sql_repair.txt")
    human_prompt = (
        f"Component type : {comp_type}\n"
        f"Component title: {comp_title}\n"
        f"Keys expected  : {keys_info}\n"
        f"Intent         : {intent}\n"
        f"DB type        : {db_type}   Schema: {schema_name}\n\n"
        f"BROKEN SQL:\n{failed_sql}\n\n"
        f"ERROR MESSAGE:\n{error_msg}\n"
        + schema_block
        + "\nReturn only the fixed SQL."
    )

    try:
        repaired, _ = call_global_llm(
            model_name=DASHBOARD_MODEL,
            system_prompt=system_prompt,
            human_prompt=human_prompt,
            step_name=f"SQLRepair:{comp.get('id','?')}",
            max_tokens=512,
            temperature=0.0,
        )
        repaired = _strip_llm_fences(repaired)
        repaired = _LIMIT_RE.sub("", repaired).strip()
        logger.info(f"[sql-repair] id={comp.get('id')} repaired SQL: {repaired[:200]}")
        return repaired
    except Exception as e:
        logger.warning(f"[sql-repair] id={comp.get('id')} repair LLM call failed: {e}")
        return ""


# ---------------------------------------------------------------------------
# LLM chart repair (alias mismatch between SQL output and declared keys)
# ---------------------------------------------------------------------------

def _repair_chart(
    failed_sql: str,
    chart_error: str,
    df_columns: list,
    comp: dict,
    db_type: str,
    schema_name: str,
    org_id: str = "",
    db_id: str = "",
) -> str:
    """
    LLM repair for chart generation failures (alias mismatch between SQL
    output columns and the component's declared x_key / y_key / label_key).

    When org_id + db_id are supplied (second-attempt call), the real schema is
    fetched and appended so the LLM can resolve any hallucinated column names.
    Returns corrected SQL, or "" if repair fails.
    """
    from agents.llm_calls.global_llm_call import call_global_llm
    from agents.llm_calls.llm_config import DASHBOARD_MODEL

    comp_id    = comp.get("id", "?")
    comp_type  = comp.get("type", "")
    comp_title = comp.get("title", "")

    x_key     = comp.get("x_key")     or comp.get("_x_key")
    y_key     = comp.get("y_key")     or comp.get("_y_key")
    label_key = comp.get("label_key") or comp.get("_label_key")
    value_key = comp.get("value_key") or comp.get("_value_key")

    keys_info = ", ".join(
        f"{k}={v!r}"
        for k, v in [("x_key", x_key), ("y_key", y_key),
                     ("label_key", label_key), ("value_key", value_key)]
        if v
    )

    schema_block = ""
    if org_id and db_id:
        schema_text = _fetch_schema_text_for_repair(org_id, db_id)
        if schema_text:
            schema_block = f"\nDATABASE SCHEMA:\n{schema_text}\n"
            logger.info(f"[chart-repair] id={comp_id} including schema in second repair attempt")

    from prompts.loader import load
    system_prompt = load("dashboard_prompts/chart_repair.txt")
    human_prompt = (
        f"Component type : {comp_type}\n"
        f"Component title: {comp_title}\n"
        f"Declared keys  : {keys_info}\n"
        f"DB type        : {db_type}   Schema: {schema_name}\n\n"
        f"DataFrame columns actually returned by SQL:\n  {df_columns}\n\n"
        f"Chart error:\n  {chart_error}\n\n"
        f"SQL that ran:\n{failed_sql}\n"
        + schema_block
        + "\nRewrite the SQL so aliases match the declared keys exactly."
    )

    try:
        repaired, _ = call_global_llm(
            model_name=DASHBOARD_MODEL,
            system_prompt=system_prompt,
            human_prompt=human_prompt,
            step_name=f"ChartRepair:{comp_id}",
            max_tokens=600,
            temperature=0.0,
        )
        repaired = _strip_llm_fences(repaired)
        repaired = _LIMIT_RE.sub("", repaired).strip()
        logger.info(f"[chart-repair] id={comp_id} repaired SQL: {repaired[:200]}")
        return repaired
    except Exception as e:
        logger.warning(f"[chart-repair] id={comp_id} LLM call failed: {e}")
        return ""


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
