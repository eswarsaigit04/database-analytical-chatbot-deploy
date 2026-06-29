import json
import pandas as pd
import traceback

from agents.llm_calls.llm_config import SUMMARY_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load


class ProsAndConsResponseAgent:
    """
    Agent to present advantages and disadvantages of a topic or concept
    in a clean, professional Markdown format with pros, cons, and a final verdict.
    """

    def __init__(self):
        # Load the prompt at instantiation time
        self.system_prompt = load("agents/response/pros_and_cons.txt")

    def run(
        self,
        query: str,
        sql_results: list,
        understanding: dict,
    ) -> str:
        """
        Args:
            query:         Original user question.
            sql_results:   List of row dicts returned from SQL execution (if any).
            understanding: Dict from QueryUnderstandingAgent
                           (keys: intent, entities, metrics, filters, complexity).

        Returns:
            Formatted markdown pros & cons answer string.
        """
        try:
            # Although pros & cons might not always have SQL results, if they exist we should summarize them
            df = pd.DataFrame(sql_results) if sql_results else None
            data_summary = None
            if df is not None and not df.empty:
                data_summary = {
                    "total_rows": len(df),
                    "columns":    list(df.columns),
                    "sample_rows": df.to_dict(orient="records"),
                }

            import datetime
            current_date_str = datetime.date.today().strftime("%B %Y")
            human_prompt = (
                f"User Question: {query}\n\n"
                f"Current Date: {current_date_str}\n"
                f"Intent: {understanding.get('intent', '')}\n"
                f"Metrics: {understanding.get('metrics', [])}\n"
                f"Filters: {understanding.get('filters', [])}\n\n"
            )
            if data_summary:
                human_prompt += f"Data Results:\n{json.dumps(data_summary, indent=2, default=str)}\n"

            logger.info(
                f"ProsAndConsResponseAgent: generating pros & cons for query='{query[:50]}' "
                f"with {len(sql_results) if sql_results else 0} rows."
            )

            raw_res, _ = call_global_llm(
                model_name=SUMMARY_AGENT_MODEL,
                system_prompt=self.system_prompt,
                human_prompt=human_prompt,
                step_name="ProsAndConsSummarization",
            )

            answer = raw_res.strip()
            logger.info(f"ProsAndConsResponseAgent: successfully generated answer ({len(answer)} chars)")
            return answer

        except Exception as e:
            logger.error(f"ProsAndConsResponseAgent error: {e}")
            logger.error(traceback.format_exc())
            # Fallback: simple response
            return (
                f"# Pros & Cons of the Topic\n\n"
                f"## Overview\n"
                f"We encountered an issue generating the detailed pros and cons for this query: '{query}'.\n\n"
                f"---"
            )
