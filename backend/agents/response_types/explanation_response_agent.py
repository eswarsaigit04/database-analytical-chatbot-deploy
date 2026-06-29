import json
import traceback

from agents.llm_calls.llm_config import SUMMARY_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load

class ExplanationResponseAgent:
    """
    Agent to explain business concepts, metrics, formulas, or terms to the user,
    grounding them in the connected database's schema and results if available.
    """

    def __init__(self):
        # Load the prompt at instantiation time
        self.system_prompt = load("agents/response/explanation.txt")

    def run(
        self,
        query: str,
        retrieved_schemas: list = None,
        sql_results: list = None,
    ) -> str:
        """
        Args:
            query:             Original user question or concept.
            retrieved_schemas: List of table metadata dicts representing the database schema.
            sql_results:       Optional list of row dicts returned from SQL execution (if any).

        Returns:
            Formatted markdown explanation string.
        """
        try:
            # Build clean, minimal schema context if provided
            schema_context = ""
            if retrieved_schemas:
                schema_brief = []
                for table in retrieved_schemas:
                    entry = {
                        "table_name": table.get("table_name"),
                        "columns": [
                            {"name": c.get("name"), "type": c.get("type"), "description": c.get("description")}
                            for c in table.get("columns", [])
                        ]
                    }
                    schema_brief.append(entry)
                schema_context = json.dumps(schema_brief, indent=2, default=str)

            # Build query results summary if provided
            results_context = ""
            if sql_results:
                results_context = json.dumps(sql_results[:10], indent=2, default=str)

            human_prompt = f"User Question / Concept: {query}\n\n"
            if schema_context:
                human_prompt += f"Database Schema Context:\n{schema_context}\n\n"
            if results_context:
                human_prompt += f"Query Results Context (sample):\n{results_context}\n\n"

            logger.info(
                f"ExplanationResponseAgent: generating explanation for query='{query[:50]}' "
                f"with schema={bool(retrieved_schemas)} and results={bool(sql_results)}."
            )

            raw_res, _ = call_global_llm(
                model_name=SUMMARY_AGENT_MODEL,
                system_prompt=self.system_prompt,
                human_prompt=human_prompt,
                step_name="ExplanationResponse",
            )

            answer = raw_res.strip()
            logger.info(f"ExplanationResponseAgent: successfully generated answer ({len(answer)} chars)")
            return answer

        except Exception as e:
            logger.error(f"ExplanationResponseAgent error: {e}")
            logger.error(traceback.format_exc())
            # Fallback response
            return (
                f"### Explanation of {query}\n\n"
                f"I encountered an error generating a detailed explanation, but generally, "
                f"this term relates to database analytics and metric tracking. Please try again."
            )
