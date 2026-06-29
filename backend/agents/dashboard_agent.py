"""
dashboard_agent.py
==================
Agent: Analyzes a database schema and produces a JSON dashboard configuration.

Pipeline (two focused LLM calls):
  1. _detect_domain_llm()   — LLM Call 1: compact schema summary → single domain keyword
  2. _build_system_prompt() — injects ONLY the matching domain's context from dashboard_prompts
  3. call_dashboard_llm()   — LLM Call 2: domain context + full schema → dashboard JSON
  4. _extract_json()        — parses the response, handles thinking-model output

All prompt strings live in dashboard_prompts.py.
"""

import json
import re
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple

from agents.llm_calls.llm_config import DOMAIN_DETECT_MODEL, DASHBOARD_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from agents.dashboard_prompts import (
    DOMAIN_DETECTION_SYSTEM_PROMPT,
    SCHEMA_STRUCTURAL_HINT,
    DASHBOARD_SYSTEM_PROMPT,
    DIALECT_SQL_RULES,
    DIALECT_FORMAT_EXAMPLE,
    PLANNER_SYSTEM_PROMPT,
    SQL_WRITER_SYSTEM_PROMPT,
)
from utils.logger import logger

_MAX_TABLES  = 120
_MAX_COLUMNS = 120

_VALID_DOMAINS = {
    "sales", "healthcare", "hr", "finance", "inventory",
    "logistics", "education", "vendor", "crm", "marketing",
    "manufacturing", "generic",
}


# ---------------------------------------------------------------------------
# Domain detection — Call 1
# ---------------------------------------------------------------------------

def _build_compact_schema(tables: List[Dict]) -> str:
    """Minimal schema text — table names + column names only. No sample rows."""
    lines = []
    for t in tables[:_MAX_TABLES]:
        name = t.get("table_name", "?")
        cols = [c.get("name", "?") for c in t.get("columns", [])[:_MAX_COLUMNS]]
        lines.append(f"Table: {name}  Columns: {', '.join(cols)}")
    return "\n".join(lines)


def _detect_domain_llm(tables: List[Dict]) -> Tuple[str, dict]:
    """
    LLM Call 1 — domain detection.
    Sends ONLY table names + column names (no sample data, no descriptions).
    Receives a single domain keyword (max_tokens=20, very cheap).
    Returns (domain_str, usage_dict).
    """
    step_start = time.perf_counter()
    compact_schema = _build_compact_schema(tables)
    est_tokens = (len(DOMAIN_DETECTION_SYSTEM_PROMPT) + len(compact_schema)) // 4

    logger.info(
        f"[llm-send] DomainDetection | "
        f"system={len(DOMAIN_DETECTION_SYSTEM_PROMPT)} chars | "
        f"schema_summary={len(compact_schema)} chars ({len(tables)} tables, columns only) | "
        f"estimated_input≈{est_tokens} tokens | max_output=20 tokens"
    )

    human_prompt_domain = f"DATABASE SCHEMA:\n{compact_schema}\n\nDomain:"
    raw, usage = call_global_llm(
        model_name=DOMAIN_DETECT_MODEL,
        system_prompt=DOMAIN_DETECTION_SYSTEM_PROMPT,
        human_prompt=human_prompt_domain,
        step_name="DomainDetection",
        max_tokens=20,
        temperature=0.0
    )

    elapsed = time.perf_counter() - step_start
    logger.info(
        f"[llm-recv] DomainDetection | "
        f"actual_input={usage.get('input_tokens', '?')} tokens | "
        f"actual_output={usage.get('output_tokens', '?')} tokens | "
        f"elapsed={elapsed:.2f}s | "
        f"response='{raw.strip()}'"
    )

    domain = raw.strip().lower().split()[0] if raw.strip() else "generic"
    if domain not in _VALID_DOMAINS:
        logger.warning(f"DomainDetection: unrecognised '{domain}', falling back to 'generic'")
        domain = "generic"

    logger.info(f"[domain-detect] result='{domain}' | total_elapsed={elapsed:.2f}s")
    return domain, usage


# ---------------------------------------------------------------------------
# Prompt builder — Call 2
# ---------------------------------------------------------------------------

def _build_db_context_block(db_type: str, ctx: dict) -> str:
    """Render live DB metadata (version, collation, timezone) into a prompt section."""
    if not ctx:
        return ""

    lines = ["DATABASE SERVER CONTEXT (write SQL compatible with these specifics):"]

    version = ctx.get("version", "")
    if version:
        lines.append(f"  Version   : {version}")

    collation = ctx.get("collation", "")
    if collation:
        lines.append(f"  Collation : {collation}")
        col_lower = collation.lower()
        if "_ci" in col_lower or "general" in col_lower or "unicode" in col_lower:
            lines.append("  → Case-insensitive: plain = / LIKE matching is sufficient.")
        elif "_cs" in col_lower or "bin" in col_lower or col_lower in ("c", "posix"):
            lines.append("  → Case-sensitive: use ILIKE (PostgreSQL) or LOWER(col) = LOWER(val).")

    sql_mode = ctx.get("sql_mode", "")
    if sql_mode and db_type == "mysql":
        lines.append(f"  SQL Mode  : {sql_mode}")
        if "ONLY_FULL_GROUP_BY" in sql_mode:
            lines.append("  → ONLY_FULL_GROUP_BY ON: every non-aggregated SELECT column must appear in GROUP BY.")
        if "STRICT_TRANS_TABLES" in sql_mode or "STRICT_ALL_TABLES" in sql_mode:
            lines.append("  → STRICT mode ON: avoid zero-dates, empty strings for NOT NULL numeric columns.")

    timezone = ctx.get("timezone", "")
    if timezone:
        lines.append(f"  Timezone  : {timezone}")
        if timezone.upper() not in ("UTC", "+00:00", "Z"):
            lines.append(f"  → Server timezone is {timezone}. Use explicit timezone conversions for UTC-stored dates.")

    return "\n".join(lines) + "\n"


def _build_system_prompt(db_type: str, schema_name: str, db_context: dict) -> str:
    """
    Assembles the full system prompt for dashboard generation (Call 2):
      DASHBOARD_SYSTEM_PROMPT + dialect SQL rules + DB context + format example.

    Note: the detected domain is NOT injected into the system prompt — it is
    passed as a single-sentence hint in the user prompt only. This keeps the
    system prompt completely generic so the LLM picks KPIs and charts based
    on the actual schema, not on a domain-specific template.
    """
    sql_rules     = DIALECT_SQL_RULES.get(db_type, DIALECT_SQL_RULES["postgresql"])
    fmt_example   = DIALECT_FORMAT_EXAMPLE.get(db_type, DIALECT_FORMAT_EXAMPLE["postgresql"])
    context_block = _build_db_context_block(db_type, db_context)

    return (
        DASHBOARD_SYSTEM_PROMPT
        + sql_rules.format(schema_name=schema_name)
        + ("\n" + context_block if context_block else "")
        + "\n"
        + fmt_example.format(schema_name=schema_name)
    )


# ---------------------------------------------------------------------------
# Relationship block builder (#8)
# ---------------------------------------------------------------------------

def _build_relationships_block(tables: List[Dict]) -> str:
    """
    Scan all tables for FK references and return a RELATIONSHIPS section.
    Tables with the most incoming FK references are flagged as fact tables.
    Returns an empty string if no FK relationships are found.
    """
    relationships: List[str] = []
    incoming_count: Dict[str, int] = {}

    for table in tables[:_MAX_TABLES]:
        tname = table.get("table_name", "?")
        for col in table.get("columns", [])[:_MAX_COLUMNS]:
            fk_table = col.get("foreign_key_table", "")
            if fk_table:
                relationships.append(f"  {tname}.{col.get('name', '?')} → {fk_table}")
                incoming_count[fk_table] = incoming_count.get(fk_table, 0) + 1

    if not relationships:
        return ""

    lines = ["RELATIONSHIPS (use these to JOIN tables in multi-table queries):"]
    lines.extend(relationships)

    if incoming_count:
        fact_tables = sorted(incoming_count, key=lambda k: incoming_count[k], reverse=True)[:3]
        lines.append(
            f"\nRecommended fact tables (most FK references pointing to them): "
            f"{', '.join(fact_tables)}"
        )

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Schema formatter
# ---------------------------------------------------------------------------

def _format_schema_for_prompt(tables: List[Dict]) -> str:
    """Convert table metadata list into a text block for the LLM (Call 2)."""
    lines = []
    for i, table in enumerate(tables[:_MAX_TABLES], 1):
        name = table.get("table_name", "?")
        desc = table.get("description", "")
        lines.append(f"{i}. {name}" + (f" — {desc}" if desc else ""))

        for col in table.get("columns", [])[:_MAX_COLUMNS]:
            col_name = col.get("name", "?")
            col_type = col.get("type", "?")
            parts    = [f"   - {col_name}: {col_type}"]
            if col.get("is_pk"):
                parts.append("[PK]")
            if col.get("foreign_key_table"):
                parts.append(f"[FK → {col['foreign_key_table']}]")
            unique_v = col.get("unique_values", [])
            if unique_v:
                n = len(unique_v)
                sample = ", ".join(str(v) for v in unique_v[:5])
                # distinct≥N means actual cardinality is at least N (sample was capped)
                cardinality = f"distinct≥{n}, likely higher — avoid GROUP BY" if n >= 5 else f"distinct={n}"
                parts.append(f"({cardinality}; sample: {sample}{'...' if n > 5 else ''})")
            lines.append(" ".join(parts))

        sample_rows = table.get("sample_rows", {})
        first_rows  = sample_rows.get("first", []) if isinstance(sample_rows, dict) else sample_rows
        last_rows   = sample_rows.get("last",  []) if isinstance(sample_rows, dict) else []

        if first_rows:
            headers     = list(first_rows[0].keys())[:_MAX_COLUMNS]
            header_line = " | ".join(str(h)[:18] for h in headers)
            sep         = "-" * len(header_line)

            lines.append(f"   Sample data — FIRST {len(first_rows)} rows (earliest records):")
            lines.append(f"   {header_line}")
            lines.append(f"   {sep}")
            for row in first_rows:
                lines.append("   " + " | ".join(str(row.get(h, ""))[:18] for h in headers))

            if last_rows:
                lines.append(f"   ... (rows in between omitted) ...")
                lines.append(f"   LAST {len(last_rows)} rows (most recent records):")
                lines.append(f"   {header_line}")
                lines.append(f"   {sep}")
                for row in last_rows:
                    lines.append("   " + " | ".join(str(row.get(h, ""))[:18] for h in headers))

        # Inject column statistics if collected
        col_stats = table.get("column_stats", {})
        if col_stats:
            lines.append("   Column Statistics:")
            for col_name, stats in col_stats.items():
                if col_name == "__table__":
                    continue
                stat_parts = []
                if "null_pct" in stats:
                    stat_parts.append(f"null={stats['null_pct']}%")
                if "min_val" in stats and stats["min_val"] is not None:
                    stat_parts.append(f"min={stats['min_val']}")
                if "max_val" in stats and stats["max_val"] is not None:
                    stat_parts.append(f"max={stats['max_val']}")
                if "avg_val" in stats and stats["avg_val"] is not None:
                    stat_parts.append(f"avg={stats['avg_val']}")
                if stats.get("has_negatives"):
                    stat_parts.append("has_negatives=True")
                if "cardinality" in stats:
                    stat_parts.append(f"cardinality={stats['cardinality']}")
                if stats.get("distinct_values"):
                    stat_parts.append(f"values={stats['distinct_values'][:10]}")
                if stat_parts:
                    lines.append(f"     - {col_name}: {', '.join(stat_parts)}")

        # Inject temporal coverage if collected
        temp_cov = table.get("temporal_coverage", {})
        if temp_cov:
            lines.append("   Temporal Coverage:")
            for col_name, cov in temp_cov.items():
                cov_parts = [
                    f"range=[{cov.get('min_date')} to {cov.get('max_date')}]",
                    f"months={cov.get('distinct_months')}",
                    f"years={cov.get('distinct_years')}",
                    f"days_since_last={cov.get('days_since_last')}",
                ]
                if not cov.get("growth_kpi_safe"):
                    cov_parts.append("growth_rate_unsafe=True (insufficient periods)")
                if not cov.get("monthly_chart_safe"):
                    cov_parts.append("monthly_chart_unsafe=True (insufficient months)")
                lines.append(f"     - {col_name}: {', '.join(cov_parts)}")

        lines.append("")

    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# JSON extractor — handles thinking-model output and markdown fences
# ---------------------------------------------------------------------------

def _extract_json(raw: str) -> Optional[Dict]:
    # Capture reasoning before stripping — log for debugging (#6)
    think_match = re.search(r"<think>(.*?)</think>", raw, re.DOTALL | re.IGNORECASE)
    if think_match:
        reasoning = think_match.group(1).strip()
        if reasoning:
            logger.debug(f"[llm-reasoning] {reasoning[:4000]}")

    # Strip <think>…</think> blocks
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
    # Strip markdown fences
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Anchor on dashboard_title key
    dash_match = re.search(r'\{"dashboard_title".*\}', cleaned, re.DOTALL)
    if dash_match:
        try:
            return json.loads(dash_match.group())
        except json.JSONDecodeError:
            pass

    # Walk every { and try to extract valid JSON
    for m in reversed(list(re.finditer(r'\{', cleaned))):
        candidate = cleaned[m.start():]
        depth = 0
        for i, ch in enumerate(candidate):
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(candidate[:i + 1])
                    except json.JSONDecodeError:
                        break

    return None


# ---------------------------------------------------------------------------
# Planner — Call 2  (#12)
# ---------------------------------------------------------------------------

def _plan_dashboard_llm(
    domain: str,
    db_type: str,
    schema_name: str,
    db_context: dict,
    schema_text: str,
    relationships_text: str,
) -> Tuple[Optional[Dict], dict]:
    """
    Call 2 — Planner.
    Decides WHAT to visualize (component types, keys, intents) with NO SQL.
    Cheap output (~1-2k tokens); SQL is generated separately in Call 3.
    """
    step_start = time.perf_counter()
    context_block    = _build_db_context_block(db_type, db_context)
    system_prompt    = PLANNER_SYSTEM_PROMPT + ("\n" + context_block if context_block else "")

    human_prompt = (
        f"DATABASE TYPE:   {db_type}\n"
        f"SCHEMA NAME:     {schema_name}\n"
        f"DETECTED DOMAIN: {domain.upper()}\n"
        f"{SCHEMA_STRUCTURAL_HINT}\n\n"
        + (f"{relationships_text}\n\n" if relationships_text else "")
        + f"DATABASE SCHEMA:\n{schema_text}\n\n"
        "Generate the dashboard component plan now. No SQL — types, titles, intents, table references only."
    )

    logger.info(
        f"[llm-send] DashboardPlanner | domain={domain} | "
        f"system={len(system_prompt)} chars | human={len(human_prompt)} chars | "
        f"estimated_input≈{(len(system_prompt) + len(human_prompt)) // 4} tokens"
    )

    raw, usage = call_global_llm(
        model_name=DASHBOARD_MODEL,
        system_prompt=system_prompt,
        human_prompt=human_prompt,
        step_name="DashboardPlanner",
        max_tokens=4500,
        temperature=0.1,
    )

    elapsed = time.perf_counter() - step_start
    logger.info(
        f"[llm-recv] DashboardPlanner | "
        f"input={usage.get('input_tokens','?')} output={usage.get('output_tokens','?')} tokens | "
        f"elapsed={elapsed:.2f}s"
    )

    plan = _extract_json(raw)

    return plan, usage


# ---------------------------------------------------------------------------
# Python + SQL Writer — Call 3
# ---------------------------------------------------------------------------

def _write_sql_llm(
    components: List[Dict],
    db_type: str,
    schema_name: str,
    db_context: dict,
    schema_text: str = "",
) -> Tuple[Dict[str, dict], dict]:
    """
    Call 3 — SQL Writer.
    Takes the component plan (no SQL) and writes the SQL query for every component
    in one LLM call.
    Returns a mapping {component_id → {sql}} and usage dict.
    """
    step_start = time.perf_counter()
    sql_rules     = DIALECT_SQL_RULES.get(db_type, DIALECT_SQL_RULES["postgresql"])
    context_block = _build_db_context_block(db_type, db_context)
    system_prompt = (
        SQL_WRITER_SYSTEM_PROMPT
        + sql_rules.format(schema_name=schema_name)
        + ("\n" + context_block if context_block else "")
    )

    plan_text = json.dumps(
        [
            {k: v for k, v in c.items() if k not in ("sql", "python")}
            for c in components
        ],
        indent=2,
    )

    human_prompt = (
        f"DATABASE TYPE: {db_type}\n"
        f"SCHEMA NAME:   {schema_name}\n\n"
        + (f"DATABASE SCHEMA (use ONLY these exact column names):\n{schema_text}\n\n" if schema_text else "")
        + f"COMPONENT PLAN:\n{plan_text}\n\n"
        "Write SQL for every component. "
        "Return ONLY the JSON object {{ id: \"SQL_QUERY\" }}."
    )

    logger.info(
        f"[llm-send] DashboardSQLWriter | components={len(components)} | "
        f"system={len(system_prompt)} chars | human={len(human_prompt)} chars | "
        f"estimated_input≈{(len(system_prompt) + len(human_prompt)) // 4} tokens"
    )

    raw, usage = call_global_llm(
        model_name=DASHBOARD_MODEL,
        system_prompt=system_prompt,
        human_prompt=human_prompt,
        step_name="DashboardSQLWriter",
        max_tokens=8000,
        temperature=0.0,
    )

    elapsed = time.perf_counter() - step_start
    logger.info(
        f"[llm-recv] DashboardSQLWriter | "
        f"input={usage.get('input_tokens','?')} output={usage.get('output_tokens','?')} tokens | "
        f"elapsed={elapsed:.2f}s"
    )

    raw_map = _extract_json(raw)
    if not isinstance(raw_map, dict):
        logger.warning(
            f"DashboardSQLWriter: could not parse response. Raw: {raw[:400]}"
        )
        raw_map = {}

    # Normalise: each value must be a dict with sql key.
    code_map: Dict[str, dict] = {}
    for comp_id, val in raw_map.items():
        if isinstance(val, dict):
            code_map[comp_id] = {
                "sql": val.get("sql", "") or "",
                "python": None,
            }
        elif isinstance(val, str):
            code_map[comp_id] = {"sql": val, "python": None}

    logger.info(
        f"DashboardSQLWriter: got SQL for "
        f"{len(code_map)}/{len(components)} components."
    )
    return code_map, usage


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------

class DashboardAgent:
    """
    Converts DB schema metadata into a dashboard configuration JSON.
    Three-call pipeline:
      Call 1 — Domain detection     (cheap, max_tokens=20)
      Call 2 — Planner              (component plan, no SQL)
      Call 3 — SQL Writer           (SQL query for each component)
    All prompt strings live in dashboard_prompts.py.
    """

    def run(
        self,
        tables: List[Dict[str, Any]],
        db_type: str = "postgresql",
        schema_name: str = "public",
        db_context: Optional[Dict] = None,
    ) -> Optional[Dict[str, Any]]:
        agent_start = time.perf_counter()

        if not tables:
            logger.warning("DashboardAgent: no tables provided.")
            return None

        # Call 1: Domain detection (compact schema, max_tokens=20)
        domain, domain_usage = _detect_domain_llm(tables)

        # Build shared context used by both Call 2 and Call 3
        schema_text        = _format_schema_for_prompt(tables)
        relationships_text = _build_relationships_block(tables)
        ctx                = db_context or {}

        try:
            # Call 2: Planner — decides WHAT (types, keys, intents) — no SQL/Python
            plan, plan_usage = _plan_dashboard_llm(
                domain, db_type, schema_name, ctx, schema_text, relationships_text
            )

            print("=============================================================================================================================plan:\n",plan)
            if not plan or not isinstance(plan.get("components"), list) or not plan["components"]:
                logger.error(
                    f"DashboardAgent: planner returned no components. "
                    f"Raw plan keys={list((plan or {}).keys())}"
                )
                return None

            components = plan["components"]

            # Call 3: SQL Writer — writes SQL for every component
            code_map, writer_usage = _write_sql_llm(
                components, db_type, schema_name, ctx, schema_text
            )

            # Merge sql + python into components; missing entries fail gracefully in execution
            missing = []
            for comp in components:
                entry = code_map.get(comp.get("id", ""), {})
                comp["sql"]    = entry.get("sql", "") or ""
                comp["python"] = entry.get("python") or None
                if not comp["sql"]:
                    missing.append(comp.get("id"))

            if missing:
                logger.warning(f"DashboardAgent: no SQL generated for components: {missing}")

            total_elapsed = time.perf_counter() - agent_start
            logger.info(
                f"DashboardAgent: {len(components)} components for domain='{domain}' | "
                f"code_coverage={len(code_map)}/{len(components)} | "
                f"total_elapsed={total_elapsed:.2f}s"
            )

            plan["token_usage"] = {
                "domain":        domain_usage,
                "planner":       plan_usage,
                "python_writer": writer_usage,
            }
            return plan

        except Exception as e:
            logger.error(f"DashboardAgent.run failed — {e}")
            logger.error(traceback.format_exc())
            return None
