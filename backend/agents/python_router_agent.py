import os

from agents.llm_calls.llm_config import PYTHON_ROUTER_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json


SYSTEM_PROMPT = """
You are a data analysis router for an AI assistant.

Decide whether the user's analysis request requires Python code + visualization,
or can be answered with SQL aggregations alone.

Choose SQL_ONLY if:
- Simple aggregates (SUM, COUNT, AVG, GROUP BY)
- Basic comparisons between a few categories
- Filtering and counting records

Choose SQL_AND_PYTHON if:
- User explicitly asks for a chart, plot, graph, or visualization
- Trend lines, time-series analysis
- Statistical analysis (correlation, regression, distribution)
- Comparing many categories visually
- Complex multi-dimensional analysis

Return ONLY: SQL_ONLY or SQL_AND_PYTHON (nothing else).
"""


class PythonRouterAgent:
    """
    Agent 9: For ANALYSIS queries, decides whether to use SQL only
    or also generate Python code for visualization/statistical analysis.
    """

    def run(self, query: str, understanding: dict) -> str:
        """
        Args:
            query: Original user question.
            understanding: Dict from QueryUnderstandingAgent.

        Returns:
            "SQL_ONLY" or "SQL_AND_PYTHON"
        """
        try:
            human_prompt = (
                f"User Query: {query}\n"
                f"Understanding: {json.dumps(understanding)}"
            )
            raw_res, _ = call_global_llm(
                model_name=PYTHON_ROUTER_AGENT_MODEL,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="Python Routing"
            )
            result = raw_res.strip().upper()
            mode = "SQL_AND_PYTHON" if "PYTHON" in result else "SQL_ONLY"
            logger.info(f"PythonRouterAgent: '{query[:60]}' → {mode}")
            return mode

        except Exception as e:
            logger.error(f"PythonRouterAgent error: {e}")
            logger.error(traceback.format_exc())
            return "SQL_ONLY"  # safe fallback
