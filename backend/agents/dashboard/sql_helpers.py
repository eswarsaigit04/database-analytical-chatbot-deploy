"""
sql_helpers.py
==============
SQL pre-processing and repair utilities used by the dashboard executor.

  sanitize_pg_round   — fix ROUND(float, n) → ROUND(float::NUMERIC, n) for PostgreSQL
  strip_limits        — remove LLM-emitted LIMIT/FETCH/OFFSET/TOP clauses
  inject_period_where — wrap SQL with a time-period filter
  repair_sql          — single-shot LLM repair on SQL execution failure
  VALID_GRANULARITIES — set of accepted time granularity strings
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Dict, Optional

from utils.logger import logger


VALID_GRANULARITIES = {"day", "week", "month", "quarter", "year"}

# ---------------------------------------------------------------------------
# ROUND cast fix for PostgreSQL
# ---------------------------------------------------------------------------

def sanitize_pg_round(sql: str) -> str:
    """
    PostgreSQL has no ROUND(double precision, integer) overload.
    Rewrite ROUND(<expr>, <digits>) → ROUND((<expr>)::NUMERIC, <digits>).
    Skips expressions that already contain ::NUMERIC.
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
# LIMIT / FETCH / OFFSET / TOP remover
# ---------------------------------------------------------------------------

_LIMIT_RE = re.compile(
    r"\bLIMIT\s+\d+\b"
    r"|\bFETCH\s+FIRST\s+\d+\s+ROWS?\s+ONLY\b"
    r"|\bOFFSET\s+\d+\b"
    r"|\bTOP\s+\d+\b",
    re.IGNORECASE,
)


def strip_limits(sql: str, comp_id: str = "?") -> str:
    """Remove LIMIT/FETCH/OFFSET/TOP clauses the LLM may have emitted despite instructions."""
    cleaned = _LIMIT_RE.sub("", sql).strip().rstrip(";").strip()
    if cleaned != sql.strip().rstrip(";").strip():
        logger.warning(f"[sql-validate] id={comp_id} stripped LIMIT/FETCH/OFFSET/TOP from SQL")
    return cleaned


# ---------------------------------------------------------------------------
# Period WHERE injection
# ---------------------------------------------------------------------------

_PERIOD_CUTOFFS: Dict[str, any] = {
    "1m": lambda: datetime.utcnow() - timedelta(days=30),
    "1y": lambda: datetime.utcnow() - timedelta(days=365),
}


def inject_period_where(sql: str, time_col: str, period: str, db_type: str) -> str:
    """
    Wrap sql as a subquery and add a WHERE clause filtering to the given period.
    Safe for CTEs and nested SELECTs.
    """
    if period not in _PERIOD_CUTOFFS or not time_col:
        return sql

    cutoff_str = _PERIOD_CUTOFFS[period]().strftime("%Y-%m-%d")

    if db_type == "mysql":
        col_expr = f"`{time_col}` >= '{cutoff_str}'"
    elif db_type == "oracledb":
        col_expr = f'"{time_col}" >= DATE \'{cutoff_str}\''
    else:  # postgresql, sqlite
        col_expr = f'"{time_col}" >= \'{cutoff_str}\''

    stripped = sql.strip().rstrip(";")
    return f"SELECT * FROM ({stripped}) _period_sub WHERE {col_expr}"


# ---------------------------------------------------------------------------
# Static pre-execution fixers
# ---------------------------------------------------------------------------

def _fix_nullif(sql: str) -> str:
    """
    Fix NULLIF(expr) with a missing second argument → NULLIF(expr, 0).
    PostgreSQL requires exactly 2 args; LLMs occasionally omit the second.
    """
    def _replace(m: re.Match) -> str:
        inner = m.group(1).strip()
        # If there's already a comma at the top level, it has 2+ args — leave it.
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


def preprocess_sql(sql: str, db_type: str = "postgresql") -> str:
    """Apply all static fixers before execution."""
    if db_type == "postgresql":
        sql = sanitize_pg_round(sql)
    sql = _fix_nullif(sql)
    return sql


# ---------------------------------------------------------------------------
# LLM repair loop
# ---------------------------------------------------------------------------

def repair_sql(
    failed_sql: str,
    error_msg: str,
    comp: dict,
    db_type: str,
    schema_name: str,
) -> str:
    """
    Single-shot LLM repair attempt for a failed SQL.
    Returns corrected SQL string, or "" if repair is skipped/fails.
    """
    # First try static fixes — avoids an LLM call for known patterns
    static_fixed = preprocess_sql(failed_sql, db_type)
    if static_fixed != failed_sql:
        logger.info(f"[sql-repair] id={comp.get('id')} applied static fix")
        return static_fixed

    try:
        from agents.llm_calls.global_llm_call import call_global_llm
        from agents.llm_calls.llm_config import DASHBOARD_MODEL
    except ImportError:
        logger.warning("[sql-repair] LLM imports unavailable — skipping repair")
        return ""

    comp_type  = comp.get("type", "")
    comp_title = comp.get("title", "")
    keys_info  = ", ".join(
        f"{k}={comp.get(k)!r}"
        for k in ("value_key", "x_key", "y_key", "label_key")
        if comp.get(k)
    )
    intent = comp.get("intent", "")

    system_prompt = (
        "You are a SQL repair expert. Fix the broken SQL so it runs without errors "
        "and returns columns matching the declared keys. "
        "Output ONLY the corrected SQL — no explanation, no fences, no LIMIT."
    )
    human_prompt = (
        f"Component type : {comp_type}\n"
        f"Component title: {comp_title}\n"
        f"Keys expected  : {keys_info}\n"
        f"Intent         : {intent}\n"
        f"DB type        : {db_type}   Schema: {schema_name}\n\n"
        f"BROKEN SQL:\n{failed_sql}\n\n"
        f"ERROR MESSAGE:\n{error_msg}\n\n"
        "Return only the fixed SQL."
    )

    try:
        repaired, _ = call_global_llm(
            model_name=DASHBOARD_MODEL,
            system_prompt=system_prompt,
            human_prompt=human_prompt,
            step_name=f"SQLRepair:{comp.get('id', '?')}",
            max_tokens=512,
            temperature=0.0,
        )
        repaired = repaired.strip().strip("```sql").strip("```").strip()
        repaired = _LIMIT_RE.sub("", repaired).strip()
        logger.info(f"[sql-repair] id={comp.get('id')} repaired SQL: {repaired[:200]}")
        return repaired
    except Exception as e:
        logger.warning(f"[sql-repair] id={comp.get('id')} LLM repair failed: {e}")
        return ""
