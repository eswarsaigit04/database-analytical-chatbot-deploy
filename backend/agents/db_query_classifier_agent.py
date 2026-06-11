import os

from agents.llm_calls.llm_config import DB_QUERY_CLASSIFIER_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json


SYSTEM_PROMPT = """
You are a query classifier for a database AI assistant.

Classify the user's query into EXACTLY one of:
- SIMPLE_QA  : lookup specific records, counts, lists, basic facts, filtering rows
- ANALYSIS   : trends over time, comparisons, patterns, correlations, charts,
               visualizations, statistical summaries, or when the user explicitly
               asks to "plot", "visualize", "analyze", "compare", "trend"

Return ONLY the word: SIMPLE_QA or ANALYSIS (nothing else).
"""


class DBQueryClassifierAgent:
    """
    Agent 6: Classifies whether the DB query requires simple lookup (SIMPLE_QA)
    or deeper analysis with potential visualizations (ANALYSIS).
    """

    def run(self, query: str, understanding: dict) -> str:
        """
        Args:
            query: Original user question.
            understanding: Output dict from QueryUnderstandingAgent.

        Returns:
            "SIMPLE_QA" or "ANALYSIS"
        """
        try:
            human_prompt = (
                f"User Query: {query}\n"
                f"Query Understanding: {json.dumps(understanding)}"
            )
            raw_res, _ = call_global_llm(
                model_name=DB_QUERY_CLASSIFIER_AGENT_MODEL,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="DB Query Classification"
            )
            result = raw_res.strip().upper()
            category = "ANALYSIS" if "ANALYSIS" in result else "SIMPLE_QA"
            logger.info(f"DBQueryClassifierAgent: '{query[:60]}' → {category}")
            return category

        except Exception as e:
            logger.error(f"DBQueryClassifierAgent error: {e}")
            logger.error(traceback.format_exc())
            return "SIMPLE_QA"  # safe fallback

# Example Usage:
if __name__ == "__main__":
    agent = DBQueryClassifierAgent()
    result = agent.run("What is the capital of France?", {})
    print(f"DBQueryClassifierAgent: '{result}'")
