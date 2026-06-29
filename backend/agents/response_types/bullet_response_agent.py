import json
import pandas as pd
import traceback

from agents.llm_calls.llm_config import SUMMARY_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load


class BulletResponseAgent:
    """
    Agent to convert database results into a highly structured, readable
    Markdown bullet list summarizing key business highlights.
    """

    def __init__(self):
        # Load the prompt at instantiation time
        self.system_prompt = load("agents/response/bullet.txt")

    def run(
        self,
        query: str,
        sql_results: list,
        understanding: dict,
    ) -> str:
        """
        Args:
            query:         Original user question.
            sql_results:   List of row dicts returned from SQL execution.
            understanding: Dict from QueryUnderstandingAgent
                           (keys: intent, entities, metrics, filters, complexity).

        Returns:
            Formatted markdown bullet highlights answer string.
        """
        try:
            if not sql_results:
                return (
                    "No records were found matching your query. This may indicate "
                    "that the data does not exist for the specified criteria or time "
                    "period — try broadening the filters or adjusting the date range."
                )

            df = pd.DataFrame(sql_results)

            # Build data summary passed to the LLM
            data_summary: dict = {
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
                f"Data Results:\n{json.dumps(data_summary, indent=2, default=str)}"
            )

            logger.info(
                f"BulletResponseAgent: generating bullet highlights for query='{query[:50]}' "
                f"with {len(sql_results)} rows."
            )

            raw_res, _ = call_global_llm(
                model_name=SUMMARY_AGENT_MODEL,
                system_prompt=self.system_prompt,
                human_prompt=human_prompt,
                step_name="BulletHighlightsSummarization",
            )

            answer = raw_res.strip()
            logger.info(f"BulletResponseAgent: successfully generated answer ({len(answer)} chars)")
            return answer

        except Exception as e:
            logger.error(f"BulletResponseAgent error: {e}")
            logger.error(traceback.format_exc())
            # Fallback: simple bullet list if LLM generation fails
            lines = ["### Highlights"]
            if sql_results:
                for idx, row in enumerate(sql_results[:5]):
                    row_str = ", ".join(f"{k}: {v}" for k, v in row.items())
                    lines.append(f"• **Record {idx + 1}**: {row_str}")
            return "\n".join(lines)
