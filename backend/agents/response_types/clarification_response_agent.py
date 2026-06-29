import json
import traceback

from agents.llm_calls.llm_config import SUMMARY_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load

class ClarificationResponseAgent:
    """
    Agent to handle ambiguous, incomplete, or schema-unsupported queries,
    explaining limitations and asking clarifying questions grounded in the schema.
    """

    def __init__(self):
        # Load the prompt at instantiation time
        self.system_prompt = load("agents/response/clarification.txt")

    def run(
        self,
        query: str,
        retrieved_schemas: list,
        reason: str,
    ) -> str:
        """
        Args:
            query:             Original user question.
            retrieved_schemas: List of table metadata dicts representing the database schema.
            reason:            The specific reason for clarification.

        Returns:
            Formatted markdown clarification string.
        """
        try:
            # Build clean, minimal schema context
            schema_brief = []
            for table in retrieved_schemas or []:
                entry = {
                    "table_name": table.get("table_name"),
                    "columns": [
                        {"name": c.get("name"), "type": c.get("type"), "description": c.get("description")}
                        for c in table.get("columns", [])
                    ]
                }
                schema_brief.append(entry)
            schema_context = json.dumps(schema_brief, indent=2, default=str)

            human_prompt = (
                f"Original User Query: {query}\n\n"
                f"Clarification Reason: {reason}\n\n"
                f"Database Schema Context:\n{schema_context}\n"
            )

            logger.info(
                f"ClarificationResponseAgent: generating clarification response for query='{query[:50]}' "
                f"due to reason='{reason}'."
            )

            raw_res, _ = call_global_llm(
                model_name=SUMMARY_AGENT_MODEL,
                system_prompt=self.system_prompt,
                human_prompt=human_prompt,
                step_name="ClarificationResponse",
            )

            answer = raw_res.strip()
            logger.info(f"ClarificationResponseAgent: successfully generated answer ({len(answer)} chars)")
            return answer

        except Exception as e:
            logger.error(f"ClarificationResponseAgent error: {e}")
            logger.error(traceback.format_exc())
            # Fallback response
            return (
                f"### Clarification Required\n\n"
                f"Your query *\"{query}\"* cannot be answered directly in its current form because it is either too vague "
                f"or refers to columns/metrics not present in the database. "
                f"Please specify which tables or metrics you would like to query."
            )
