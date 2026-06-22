"""
agents/follow_up_agent.py
=========================
Generates 3 schema-grounded proactive follow-up question suggestions after
a query has been answered. Designed to run in parallel with SummaryAgent
so it adds zero wall-clock latency to the main response.
"""

import json
import re
import traceback

from agents.llm_calls.llm_config import FOLLOW_UP_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from prompts.loader import load
from utils.logger import logger


SYSTEM_PROMPT = load("agents/query/follow_up.txt")

# How many sample rows to pass — enough context, low token cost
_SAMPLE_ROWS = 5


def _build_schema_brief(retrieved_schemas: list) -> list:
    """
    Slims retrieved_schemas down to table_name + column name/type only.
    Matches the same pattern used by SQLCriticAgent — no descriptions,
    no unique_values — keeping token count lean.
    """
    brief = []
    for table in retrieved_schemas or []:
        entry = {"table_name": table.get("table_name"), "columns": []}
        for col in table.get("columns", []):
            col_entry = {"name": col.get("name"), "type": col.get("type")}
            # Preserve FK info — useful for suggesting cross-table questions
            if col.get("foreign_key_table"):
                col_entry["foreign_key_table"] = col["foreign_key_table"]
                col_entry["foreign_key_column"] = col.get("foreign_key_column")
            entry["columns"].append(col_entry)
        brief.append(entry)
    return brief


def _parse_follow_ups(raw: str) -> list:
    """
    Robustly extract a JSON array of strings from the LLM response.
    Strips markdown fences if present. Returns [] on any parse failure.
    """
    raw = raw.strip()

    # Strip optional markdown fences
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        if raw.endswith("```"):
            raw = raw[:-3].strip()

    try:
        result = json.loads(raw)
        if isinstance(result, list):
            return [str(q).strip() for q in result if q and str(q).strip()]
    except Exception:
        # Fallback: find the first [...] block in the response
        match = re.search(r"\[.*?\]", raw, re.DOTALL)
        if match:
            try:
                result = json.loads(match.group(0))
                if isinstance(result, list):
                    return [str(q).strip() for q in result if q and str(q).strip()]
            except Exception:
                pass

    return []


class FollowUpAgent:
    """
    Generates 3 proactive follow-up question suggestions after a query answer.

    Inputs (all available in SessionMemory at call time):
      - query            : standalone_query (reformulated, context-resolved)
      - understanding    : query_understanding dict (intent, entities, metrics,
                           filters, complexity)
      - retrieved_schemas: table metadata used for SQL generation
      - sql_results      : result rows returned from SQL execution

    Output:
      List of 3 question strings, or [] on failure (never raises).
    """

    def run(
        self,
        query: str,
        understanding: dict,
        retrieved_schemas: list,
        sql_results: list,
    ) -> list:
        """
        Returns a list of up to 3 follow-up question strings.
        Always returns a list (empty on failure) — never raises.
        """
        try:
            schema_brief = _build_schema_brief(retrieved_schemas)

            # Sample rows — enough context for the LLM, no bloat
            sample_rows = (sql_results or [])[:_SAMPLE_ROWS]
            columns = list(sample_rows[0].keys()) if sample_rows else []

            human_prompt = (
                f"ORIGINAL QUERY:\n{query}\n\n"
                f"QUERY UNDERSTANDING:\n"
                f"{json.dumps(understanding, indent=2, default=str)}\n\n"
                f"SCHEMA:\n"
                f"{json.dumps(schema_brief, indent=2, default=str)}\n\n"
                f"RESULT COLUMNS: {columns}\n"
                f"RESULT SAMPLE ({len(sample_rows)} rows):\n"
                f"{json.dumps(sample_rows, indent=2, default=str)}\n\n"
                f"Generate exactly 3 follow-up questions as a JSON array."
            )

            raw, _ = call_global_llm(
                model_name=FOLLOW_UP_AGENT_MODEL,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="Follow-Up Suggestions",
                max_tokens=256,
                temperature=0.7,
            )

            questions = _parse_follow_ups(raw)

            if not questions:
                logger.warning("FollowUpAgent: LLM returned no parseable questions.")
                return []

            # Cap at 3 in case the LLM returns more
            questions = questions[:3]
            logger.info(f"FollowUpAgent: generated {len(questions)} follow-up(s): {questions}")
            return questions

        except Exception as e:
            logger.warning(f"FollowUpAgent failed (non-fatal): {e}")
            logger.debug(traceback.format_exc())
            return []
