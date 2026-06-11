import os

from agents.llm_calls.llm_config import SQL_CRITIC_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json
import re
import pandas as pd


SYSTEM_PROMPT = """
You are a strict SQL reviewer for an AI data assistant.

Given:
1. The user's original question
2. The structured query understanding
3. The retrieved database schema (relevant tables/columns)
4. The SQL query that was generated
5. A sample of the rows the SQL actually returned

Your job: decide whether the SQL query, AND the data it returned, correctly
and completely answer the user's question.

Check ALL of the following:
- Does the SQL select the correct tables/columns matching the user's intent?
- Are filters/WHERE clauses correct (right values, right columns)?
- Are aggregations (COUNT/SUM/AVG/GROUP BY) appropriate for the question?
- Are JOIN conditions correct (right keys, right direction)?
- Does the result set actually contain the information the user asked for?
- Is the result obviously wrong (e.g. all NULLs, single 0 row when data should exist,
  missing the entity the user asked about, wrong granularity)?
- For "top N" / "latest" / "last month" — are ORDER BY / LIMIT / date filters present?

Output STRICT JSON ONLY (no markdown, no commentary), in this exact shape:
{
  "approved": true | false,
  "feedback": "<empty string if approved, OR a precise, actionable explanation of what is wrong and how to fix the SQL>"
}

Be strict but fair. If the SQL is correct and the results plausibly answer the
question, approve it. Otherwise, give specific, fixable feedback (e.g.
"Missing GROUP BY org_name" or "WHERE status filter should use ILIKE 'open%' not = 'OPEN'").
"""


def _parse_critic_response(raw: str) -> dict:
    """Robustly extract the JSON verdict from the LLM response."""
    raw = raw.strip()
    # Strip optional markdown fences
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        if raw.endswith("```"):
            raw = raw[:-3].strip()

    try:
        return json.loads(raw)
    except Exception:
        # Fallback: regex out the first {...} block
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
    # Default to "approved" so we don't block the user on a parser error
    return {"approved": True, "feedback": ""}


class SQLCriticAgent:
    """
    Critic agent for SQL generation.

    Validates that the generated SQL — together with the data it returned —
    actually answers the user's question. Returns a verdict + actionable
    feedback that the SQLGeneratorAgent can use to regenerate.
    """

    def run(
        self,
        query: str,
        understanding: dict,
        retrieved_schemas: list,
        generated_sql: str,
        sql_results: list,
    ) -> dict:
        """
        Args:
            query:             Original user question.
            understanding:     Output from QueryUnderstandingAgent.
            retrieved_schemas: Enriched table metadata used for SQL gen.
            generated_sql:     The SQL that was produced and executed.
            sql_results:       List of row dicts returned by execution.

        Returns:
            { "approved": bool, "feedback": str }
        """
        try:
            # Build a compact preview of the result set for the critic
            row_count = len(sql_results) if sql_results else 0
            sample_rows = []
            columns: list = []
            if sql_results:
                df = pd.DataFrame(sql_results)
                columns = list(df.columns)
                sample_rows = df.head(5).to_dict(orient="records")

            # Trim schema context to keep the prompt small
            schema_brief = []
            for t in retrieved_schemas or []:
                table_entry = {
                    "table_name": t.get("table_name"),
                    "columns": []
                }
                if t.get("description"):
                    table_entry["description"] = t["description"]

                for c in t.get("columns", []):
                    col_entry = {
                        "name": c.get("name"),
                        "type": c.get("type"),
                    }
                    # Only add these if they have meaningful values
                    for key in [
                        "is_primary_key", "is_pk", "foreign_key_table",
                        "foreign_key_column", "description"
                    ]:
                        val = c.get(key)
                        if val is not None:
                            col_entry[key] = val
                    table_entry["columns"].append(col_entry)
                schema_brief.append(table_entry)

            human_prompt = (
                f"User Question:\n{query}\n\n"
                f"Query Understanding:\n{json.dumps(understanding, indent=2, default=str)}\n\n"
                f"Retrieved Schema:\n{json.dumps(schema_brief, indent=2, default=str)}\n\n"
                f"Generated SQL:\n{generated_sql}\n\n"
                f"Result Stats:\n"
                f"  row_count: {row_count}\n"
                f"  columns:   {columns}\n"
                f"  sample (first 5 rows):\n{json.dumps(sample_rows, indent=2, default=str)}\n\n"
                f"Now produce the JSON verdict."
            )

            raw_res, _ = call_global_llm(
                model_name=SQL_CRITIC_AGENT_MODEL,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="SQL Criticism"
            )
            raw = raw_res
            verdict = _parse_critic_response(raw)

            approved = bool(verdict.get("approved", True))
            feedback = str(verdict.get("feedback", "") or "").strip()

            logger.info(
                f"SQLCriticAgent | approved={approved} | "
                f"feedback={'<none>' if not feedback else feedback[:160]}"
            )
            return {"approved": approved, "feedback": feedback}

        except Exception as e:
            logger.error(f"SQLCriticAgent error: {e}")
            logger.error(traceback.format_exc())
            # Fail-open: don't block the user on critic errors
            return {"approved": True, "feedback": ""}
