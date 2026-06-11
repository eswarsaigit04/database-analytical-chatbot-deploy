import os

from agents.llm_calls.llm_config import SUMMARY_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json
import pandas as pd


SYSTEM_PROMPT = """
You are a professional data analyst assistant.

Given:
1. The user's original question
2. The query intent/understanding
3. A summary of the database results (total rows, statistical metrics, and a few sample rows)

Write a clear, concise, professional natural-language answer.

Guidelines:
- Lead with the direct answer to the question
- Include key numbers, totals, or notable findings from the provided statistics
- If no data was returned, politely say so and suggest possible reasons
- Keep the response to 2-5 sentences
- Do not use the single # to format the text use if needed double
- Do NOT mention SQL or technical details unless explicitly asked
- IMPORTANT: You are provided with a statistical summary and a sample of the data to reduce token usage. Do NOT mention that you only have a "sample", "preview", or "incomplete data". Answer confidently using the provided statistics as if you have analyzed the full dataset.
"""


class SummaryAgent:
    """
    Agent 8: Converts raw database results into a concise natural-language answer.
    """

    def run(
        self,
        query: str,
        sql_results: list,
        understanding: dict,
        org_settings: dict = None,
    ) -> str:
        """
        Args:
            query: Original user question.
            sql_results: List of row dicts returned from SQL execution.
            understanding: Dict from QueryUnderstandingAgent.

        Returns:
            Natural language summary string.
        """
        try:
            if not sql_results:
                return (
                    "No data was found matching your query. "
                    "This could mean the records don't exist or the filters are too restrictive."
                )

            df = pd.DataFrame(sql_results)

            # Build a concise data summary
            data_summary = {
                "total_rows": len(df),
                "columns": list(df.columns),
                "sample_rows": df.head(10).to_dict(orient="records"),
            }

            # Add basic numeric stats if there are numeric columns
            numeric_cols = df.select_dtypes(include="number").columns.tolist()
            if numeric_cols:
                data_summary["numeric_stats"] = (
                    df[numeric_cols].describe().to_dict()
                )

            human_prompt = (
                f"User Question: {query}\n\n"
                f"Intent: {understanding.get('intent', '')}\n"
                f"Metrics: {understanding.get('metrics', [])}\n\n"
                f"Data Results:\n{json.dumps(data_summary, indent=2, default=str)}"
            )

            # Build personalized system prompt
            effective_prompt = SYSTEM_PROMPT
            settings = org_settings or {}
            personalization_additions = []

            answer_format = settings.get("answer_format")
            if answer_format == "bullets":
                personalization_additions.append(
                    "FORMAT RULE: Present your answer as a concise bullet-point list. "
                    "Use '•' for each bullet."
                )
            elif answer_format == "table":
                personalization_additions.append(
                    "FORMAT RULE: If applicable, present the key findings in a markdown table. "
                    "Follow the table with a 1-2 sentence summary."
                )
            elif answer_format == "paragraph":
                personalization_additions.append(
                    "FORMAT RULE: Write your answer as one or two clear prose paragraphs."
                )

            custom_instr = settings.get("custom_instructions", "")
            if custom_instr and custom_instr.strip():
                personalization_additions.append(
                    f"ORGANIZATION CUSTOM INSTRUCTION: {custom_instr.strip()}"
                )

            if personalization_additions:
                effective_prompt += (
                    "\n\nORGANIZATION PERSONALIZATION RULES (override defaults if conflicting):\n"
                    + "\n".join(f"- {r}" for r in personalization_additions)
                    + "\n"
                )

            raw_res, _ = call_global_llm(
                model_name=SUMMARY_AGENT_MODEL,
                system_prompt=effective_prompt,
                human_prompt=human_prompt,
                step_name="Summarization"
            )
            answer = raw_res
            logger.info("SummaryAgent: Generated summary.")
            logger.info(f"SummaryAgent: Summary - {answer}")
            return answer.strip()

        except Exception as e:
            logger.error(f"SummaryAgent error: {e}")
            logger.error(traceback.format_exc())
            return f"The query returned {len(sql_results)} records."
