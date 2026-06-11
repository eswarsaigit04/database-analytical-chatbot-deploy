import os

from agents.llm_calls.llm_config import QUERY_UNDERSTANDING_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json


SYSTEM_PROMPT = """
You are an expert data analyst AI assistant.

Given:
1. A user's question
2. Retrieved database schema (tables, columns, descriptions)

Produce a structured understanding of what the user wants.

Return ONLY a valid JSON object with exactly these keys:
{
    "intent":     "One sentence describing what the user wants",
    "entities":   ["main", "entities", "involved"],
    "metrics":    ["metrics or calculations needed"],
    "filters":    ["any filters or conditions mentioned"],
    "complexity": "SIMPLE or COMPLEX"
}

Rules:
- SIMPLE: single table, no joins, basic count/list/filter
- COMPLEX: multiple tables, joins, aggregations, trends, comparisons
- No markdown, no explanation — ONLY the JSON object.
"""


class QueryUnderstandingAgent:
    """
    Agent 5: Deeply analyzes the user's intent from the query + retrieved schema
    + conversation history.

    Output: structured understanding dict with intent, entities, metrics, filters, complexity.
    """

    def run(
        self,
        query: str,
        retrieved_schemas: list
    ) -> dict:
        """
        Args:
            query: Original user question.
            retrieved_schemas: List of table metadata dicts from RetrievalAgent.

        Returns:
            Dict with keys: intent, entities, metrics, filters, complexity.
        """
        try:
            logger.info(f"QueryUnderstandingAgent: {query}")
            logger.info(f"QueryUnderstandingAgent: {retrieved_schemas}")
            # Truncate schema to avoid exceeding context limits
            schema_text = json.dumps(retrieved_schemas, indent=2, default=str)
            logger.info(f"QueryUnderstandingAgent: {schema_text}")

            human_prompt = (
                f"User Query: {query}\n\n"
                f"Retrieved Database Schema:\n{schema_text}"
            )

            raw_res, _ = call_global_llm(
                model_name=QUERY_UNDERSTANDING_AGENT_MODEL,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="Query Understanding"
            )
            raw = raw_res

            # Strip markdown fences
            raw = raw.strip()
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()

            result = json.loads(raw)
            
            logger.info(f"QueryUnderstandingAgent: {result}")
            return result

        except Exception as e:
            logger.error(f"QueryUnderstandingAgent error: {e}")
            logger.error(traceback.format_exc())

            # Safe fallback
            return {
                "intent": query,
                "entities": [],
                "metrics": [],
                "filters": [],
                "complexity": "SIMPLE"
            }
