import os

from agents.llm_calls.llm_config import QUERY_SPLITTER_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json


SYSTEM_PROMPT = """
You are an expert Query Decomposer for a database AI assistant.

Break the user's question into 1-3 simple, atomic sub-queries.
Each sub-query should target a specific piece of information needed to answer the full question.

Rules:
- If the question is simple and targets one thing → return exactly 1 sub-query
- If the question has 2-3 distinct parts → return 2-3 sub-queries
- Each sub-query should be a short phrase describing what data to find
- Do NOT generate SQL — just short descriptive phrases

Return ONLY a valid JSON array of strings. No markdown, no explanation.

Examples:
Input: "How many open matters are there?"
Output: ["count of open matters"]

Input: "How many matters does each client have and what is their total spend?"
Output: ["number of matters per client", "total spend per client"]

Input: "Show me invoices for John Smith sorted by amount"
Output: ["invoices for John Smith", "invoice amounts"]
"""


class QuerySplitterAgent:
    """
    Agent 3: Breaks a complex multi-part query into 1-3 atomic sub-queries
    used for better vector retrieval coverage.
    """

    def run(self, query: str) -> list:
        """
        Args:
            query: The original user question.

        Returns:
            List of 1-3 sub-query strings.
        """
        try:
            # raw, _ = call_global_llm(
            #     model_name=QUERY_SPLITTER_AGENT_MODEL,
            #     system_prompt=SYSTEM_PROMPT,
            #     human_prompt=f"User Question: {query}",
            #     step_name="Query Splitting"
            # )

            # # Strip markdown fences if present
            # raw = raw.strip()
            # if "```json" in raw:
            #     raw = raw.split("```json")[1].split("```")[0].strip()
            # elif "```" in raw:
            #     raw = raw.split("```")[1].split("```")[0].strip()

            # result = json.loads(raw)

            # if isinstance(result, list) and all(isinstance(s, str) for s in result):
            #     sub_queries = [q.strip() for q in result if q.strip()]
            #     logger.info(f"QuerySplitterAgent: {len(sub_queries)} sub-queries → {sub_queries}")
            #     return sub_queries
            query = query.lower()

            return [query]

        except Exception as e:
            logger.error(f"QuerySplitterAgent error: {e}")
            logger.error(traceback.format_exc())
            return [query]  # fallback: use original query
