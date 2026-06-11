from agents.llm_calls.llm_config import SQL_GENERATOR_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json


# ---------------------------------------------------------------------------
# Base rules injected into every dialect prompt
# ---------------------------------------------------------------------------
_BASE_RULES = """
Rules:
1. Return ONLY the SQL query — no markdown, no explanation, no comments.
2. Use the retrieved schema context to identify correct tables and columns.
3. Only generate SELECT queries — never INSERT, UPDATE, DELETE, DROP, TRUNCATE.
4. When filtering on text values, use the matched_unique_values from the schema for exact matching.
5. Use table/column aliases for readability.
6. Handle NULLs appropriately (IS NULL / IS NOT NULL).
7. VERY IMPORTANT: For date/temporal queries (e.g., "October", "last month") without a specific year, DO NOT use CURRENT_DATE or assume the current year. The data is historical (e.g. 2014-2017). Instead, aggregate across all years, OR find the most recent date in the table using a subquery (e.g., `(SELECT MAX(date_col) FROM ...)`).
8. Wrap each SELECT in parentheses when using UNION/UNION ALL with ORDER BY or LIMIT, or use CTEs so each subquery applies its own ordering and limiting before the union.
9. Use SQL syntax and functions compatible with the database version provided. If version is unknown, use conservative syntax compatible with all versions.

Output:
```sql
your sql query here
```
"""


# ---------------------------------------------------------------------------
# Build context-aware rules from fetched DB metadata
# ---------------------------------------------------------------------------

def _build_db_context_block(db_type: str, ctx: dict) -> str:
    """
    Builds a DB-context section injected after the dialect system prompt.
    Covers: version, collation (case-sensitivity), SQL mode (MySQL), timezone.
    """
    if not ctx:
        return ""

    lines = ["DATABASE CONTEXT (use this to generate compatible, correct SQL):"]

    version = ctx.get("version", "")
    if version:
        lines.append(f"  Version   : {version}")

    collation = ctx.get("collation", "")
    if collation:
        lines.append(f"  Collation : {collation}")
        # Case-sensitivity rule derived from collation name
        col_lower = collation.lower()
        if "_ci" in col_lower or "general" in col_lower or "unicode" in col_lower:
            lines.append(
                "  → Collation is CASE-INSENSITIVE: plain = or LIKE matching is sufficient; "
                "no need to wrap columns in LOWER() or UPPER() for equality checks."
            )
        elif "_cs" in col_lower or "bin" in col_lower or col_lower in ("c", "posix"):
            lines.append(
                "  → Collation is CASE-SENSITIVE: use LOWER(col) = LOWER(:val) or ILIKE (PG) "
                "for case-insensitive text searches."
            )

    sql_mode = ctx.get("sql_mode", "")
    if sql_mode and db_type == "mysql":
        lines.append(f"  SQL Mode  : {sql_mode}")
        if "ONLY_FULL_GROUP_BY" in sql_mode:
            lines.append(
                "  → ONLY_FULL_GROUP_BY is ON: every non-aggregated column in SELECT "
                "MUST appear in the GROUP BY clause. Do NOT select columns that are "
                "absent from GROUP BY without wrapping them in an aggregate function."
            )
        if "STRICT_TRANS_TABLES" in sql_mode or "STRICT_ALL_TABLES" in sql_mode:
            lines.append(
                "  → STRICT mode is ON: avoid zero-dates ('0000-00-00'), empty strings "
                "for NOT NULL numeric columns, and values that exceed column length."
            )

    timezone = ctx.get("timezone", "")
    if timezone:
        lines.append(f"  Timezone  : {timezone}")
        if timezone.upper() not in ("UTC", "+00:00", "Z"):
            lines.append(
                f"  → Server timezone is {timezone} (not UTC). When filtering by date ranges "
                "use explicit TIMEZONE conversions if data is stored in UTC. "
                "Prefer range filters over EXTRACT(year/month) to stay index-friendly."
            )

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Dialect-specific prompt templates
# {schema_name} is filled at runtime — NEVER hardcoded
# ---------------------------------------------------------------------------
_DIALECT_PROMPTS = {
    "postgresql": """
You are an expert PostgreSQL developer.
Convert the user question into a valid, optimized PostgreSQL SELECT query.

CRITICAL: ALWAYS prefix EVERY table name with the schema "{schema_name}".
Example: SELECT * FROM {schema_name}.table_name

Use ILIKE for case-insensitive text matching.
Use :: for type casting (e.g., ::date, ::numeric, ::text).
Use LIMIT for row count restriction.
{base_rules}
""",
    "mysql": """
You are an expert MySQL developer.
Convert the user question into a valid MySQL SELECT query.

CRITICAL: Tables belong to database/schema "{schema_name}".
Use backtick quoting for all identifiers: `{schema_name}`.`table_name`
Use LIKE for text matching (case-insensitive by default in MySQL).
Use CAST() or CONVERT() for type casting.
Use LIMIT for row count restriction.
{base_rules}
""",
    "oracledb": """
You are an expert Oracle SQL developer.
Convert the user question into a valid Oracle SELECT query.

CRITICAL: ALWAYS prefix EVERY table name with the schema "{schema_name}".
Example: SELECT * FROM {schema_name}.table_name

Use FETCH FIRST N ROWS ONLY for row limits (not LIMIT).
Use TO_DATE() for date literals.
Use NVL() for null handling.
Use UPPER() / LOWER() for case-insensitive matching.
{base_rules}
""",
    "sqlite": """
You are an expert SQLite developer.
Convert the user question into a valid SQLite SELECT query.

Note: SQLite does not use schema prefixes.
Schema context "{schema_name}" is for reference only — do NOT prefix tables.
Use LIMIT for row count restriction.
Use LIKE for text matching.
{base_rules}
""",
}


def _build_system_prompt(db_type: str, schema_name: str, db_context: dict = None) -> str:
    """
    Builds the SQL generation system prompt for the given db_type,
    with the exact schema_name and live DB context injected dynamically.
    """
    template = _DIALECT_PROMPTS.get(db_type, _DIALECT_PROMPTS["postgresql"])
    base = template.format(schema_name=schema_name, base_rules=_BASE_RULES)
    context_block = _build_db_context_block(db_type, db_context or {})
    return base + ("\n" + context_block if context_block else "")


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------

class SQLGeneratorAgent:
    """
    Agent 7: Generates executable SQL queries in the correct dialect
    for the target database type, using the schema_name dynamically.

    Multi-turn aware: uses conversation history so follow-up queries
    (e.g., "now only show top 5") correctly refine the previous SQL.
    """

    def run(
        self,
        query: str,
        understanding: dict,
        retrieved_schemas: list,
        db_type: str,
        schema_name: str,
        db_context: dict = None,
        previous_sql: str = None,
        error: str = None,
        org_settings: dict = None,
    ) -> str:
        """
        Args:
            query:             Original user question.
            understanding:     Dict from QueryUnderstandingAgent.
            retrieved_schemas: Enriched table metadata from RetrievalAgent.
            db_type:           "postgresql" | "mysql" | "oracledb" | "sqlite"
            schema_name:       Exact DB schema name (e.g. "legal_saas", "public", "dbo").
                               Passed dynamically — never hardcoded.
            previous_sql:      Previous SQL attempt that failed.
            error:             Execution error from the previous SQL attempt.

        Returns:
            SQL query string ready for execution.
        """
        try:
            # Build system prompt: dialect + schema_name + live DB context block
            ctx = db_context or {}
            system_prompt = _build_system_prompt(db_type, schema_name, ctx)

            # --- Inject org personalization rules ---
            settings = org_settings or {}
            personalization_rules = []
            row_limit = settings.get("row_limit")
            if row_limit and str(row_limit).isdigit() and int(row_limit) > 0:
                personalization_rules.append(
                    f"9. ORGANIZATION RULE: Always add 'LIMIT {int(row_limit)}' at the end of your SQL query "
                    f"unless the query already contains a LIMIT clause."
                )
            custom_instr = settings.get("custom_instructions", "")
            if custom_instr and custom_instr.strip():
                personalization_rules.append(
                    f"10. ORGANIZATION CUSTOM INSTRUCTION: {custom_instr.strip()}"
                )
            if personalization_rules:
                system_prompt += "\nORGANIZATION PERSONALIZATION:\n" + "\n".join(personalization_rules) + "\n"

            # Truncate schema context to stay within token limits
            schema_text = json.dumps(retrieved_schemas, indent=2, default=str)

            human_prompt = (
                f"Schema: {schema_name}\n"
                f"Database Type: {db_type}\n"
                f"\nQuery Understanding:\n{json.dumps(understanding, indent=2)}\n\n"
                f"Retrieved Database Schema:\n{schema_text}\n\n"
                f"User Question: {query}\n\n"
            )

            if previous_sql and error:
                human_prompt += (
                    f"Previous SQL Attempt:\n{previous_sql}\n\n"
                    f"Execution Error:\n{error}\n\n"
                    f"Please FIX the SQL query to resolve the above error. Only output the corrected SQL.\n\n"
                )

            sys_chars    = len(system_prompt)
            hum_chars    = len(human_prompt)
            schema_chars = len(schema_text)
            logger.info(
                f"[SQLGeneration] db_type={db_type} | schema={schema_name} | "
                f"system={sys_chars} chars | "
                f"schema_payload={schema_chars} chars ({len(retrieved_schemas)} tables) | "
                f"total_human={hum_chars} chars | "
                f"estimated_input≈{(sys_chars + hum_chars) // 4} tokens"
            )

            raw, _ = call_global_llm(
                model_name=SQL_GENERATOR_AGENT_MODEL,
                system_prompt=system_prompt,
                human_prompt=human_prompt,
                step_name="SQL Generation"
            )

            # Strip markdown fences
            raw = raw.strip()
            for fence in ["```sql", "```SQL", "```"]:
                if fence in raw:
                    raw = raw.split(fence)[1].split("```")[0]
            sql = raw.strip()

            if not sql:
                raise ValueError(
                    "LLM returned an empty SQL query. "
                    "Check the model configuration or increase the max_tokens."
                )

            # Validate it's a SELECT before it reaches the execution tool
            sql_check = sql.lstrip("(").strip().lower()
            if not (sql_check.startswith("select") or
                    sql_check.startswith("with") or
                    sql_check.startswith("show")):
                raise ValueError(
                    f"LLM returned a non-SELECT statement: {sql[:120]}"
                )

            logger.info(
                f"SQLGeneratorAgent | db_type={db_type} | schema={schema_name} | "
                f"SQL length={len(sql)} chars"
            )
            logger.debug(f"Generated SQL:\n{sql}")
            return sql

        except Exception as e:
            logger.error(f"SQLGeneratorAgent error: {e}")
            logger.error(traceback.format_exc())
            raise
