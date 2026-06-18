import os

from agents.llm_calls.llm_config import QUERY_SPLITTER_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load
import traceback
import json


SYSTEM_PROMPT = load("agent_prompts/query/split.txt")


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
