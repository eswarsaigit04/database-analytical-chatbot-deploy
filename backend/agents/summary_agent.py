import json
import pandas as pd

from agents.llm_calls.llm_config import SUMMARY_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load
import traceback


# ── Base prompt (routing instructions) ──
_BASE_PROMPT = load("agents/analysis/summarize.txt")


class SummaryAgent:
    """
    Agent 8: Converts raw database results into a concise natural-language
    answer by dynamically selecting the best specialized response agent using an LLM.
    """

    def __init__(self):
        from agents.response_types.explanation_response_agent import ExplanationResponseAgent
        from agents.response_types.tabular_response_agent import TabularResponseAgent
        from agents.response_types.ranking_response_agent import RankingResponseAgent
        from agents.response_types.kpi_response_agent import KpiResponseAgent
        from agents.response_types.bullet_response_agent import BulletResponseAgent
        from agents.response_types.clarification_response_agent import ClarificationResponseAgent
        from agents.response_types.pros_and_cons_response_agent import ProsAndConsResponseAgent

        self.explainer = ExplanationResponseAgent()
        self.tabular_analyst = TabularResponseAgent()
        self.ranking_analyst = RankingResponseAgent()
        self.kpi_analyst = KpiResponseAgent()
        self.bullet_analyst = BulletResponseAgent()
        self.clarifier = ClarificationResponseAgent()
        self.pros_cons_analyst = ProsAndConsResponseAgent()

    def run(
        self,
        query: str,
        sql_results: list,
        understanding: dict,
        org_settings: dict = None,
        query_type: str = "SIMPLE_QA",
        analysis_mode: str = "SQL_ONLY",
        has_charts: bool = False,
        retrieved_schemas: list = None,
        original_query: str = None,
    ) -> tuple[str, str]:
        """
        Args:
            query:             Original user question.
            sql_results:       List of row dicts returned from SQL execution.
            understanding:     Dict from QueryUnderstandingAgent
                               (keys: intent, entities, metrics, filters, complexity).
            org_settings:      Organisation-level personalisation overrides.
            query_type:        "SIMPLE_QA" | "ANALYSIS" (from Orchestrator routing).
            analysis_mode:     "SQL_ONLY" | "SQL_AND_PYTHON" (from Orchestrator).
            has_charts:        True when Plotly charts are being rendered alongside.
            retrieved_schemas: Optional list of table metadata dicts representing the database schema.
            original_query:    Optional original user question before reformulation.

        Returns:
            Tuple of (formatted answer string, markdown_type key).
        """
        try:
            row_count = len(sql_results) if sql_results else 0
            columns = list(sql_results[0].keys()) if sql_results else []

            # ── Ask the LLM to choose the best response agent ──
            human_prompt = (
                f"User Query: {query}\n"
                f"Original Query (if any): {original_query or ''}\n\n"
                f"Query Understanding Context:\n{json.dumps(understanding or {}, indent=2, default=str)}\n\n"
                f"SQL Results Stats:\n"
                f"- Row Count: {row_count}\n"
                f"- Columns: {columns}\n"
                f"- Has Charts: {has_charts}\n"
            )

            raw_res, _ = call_global_llm(
                model_name=SUMMARY_AGENT_MODEL,
                system_prompt=_BASE_PROMPT,
                human_prompt=human_prompt,
                step_name="ResponseRoutingDecision",
            )
            selected_agent = raw_res.strip().lower()
            logger.info(f"SummaryAgent Router: LLM selected agent '{selected_agent}' for query='{query[:60]}'")

            # ── Delegate response generation based on LLM choice ──
            if "explanation_response_agent" in selected_agent:
                logger.info("SummaryAgent: delegating response to ExplanationResponseAgent")
                answer = self.explainer.run(
                    query=query,
                    retrieved_schemas=retrieved_schemas,
                    sql_results=sql_results,
                )
                return answer, "type7_sectioned"

            if "kpi_response_agent" in selected_agent:
                logger.info("SummaryAgent: delegating response to KpiResponseAgent")
                answer = self.kpi_analyst.run(
                    query=query,
                    sql_results=sql_results,
                    understanding=understanding,
                )
                if "kpi_card" in answer:
                    return answer, "type8_kpi_card"
                else:
                    return answer, "type7_sectioned"

            if "bullet_response_agent" in selected_agent:
                logger.info("SummaryAgent: delegating response to BulletResponseAgent")
                answer = self.bullet_analyst.run(
                    query=query,
                    sql_results=sql_results,
                    understanding=understanding,
                )
                return answer, "type3_bold_bullets"

            if "ranking_response_agent" in selected_agent:
                logger.info("SummaryAgent: delegating response to RankingResponseAgent")
                answer = self.ranking_analyst.run(
                    query=query,
                    sql_results=sql_results,
                    understanding=understanding,
                )
                return answer, "type4_numbered_ranking"

            if "tabular_response_agent" in selected_agent:
                logger.info("SummaryAgent: delegating response to TabularResponseAgent")
                answer = self.tabular_analyst.run(
                    query=query,
                    sql_results=sql_results,
                    understanding=understanding,
                )
                return answer, "type5_table"

            if "clarification_response_agent" in selected_agent:
                logger.info("SummaryAgent: delegating response to ClarificationResponseAgent")
                answer = self.clarifier.run(
                    query=query,
                    retrieved_schemas=retrieved_schemas,
                    reason="The query results require additional clarification or details.",
                )
                return answer, "type7_sectioned"

            if "pros_and_cons_response_agent" in selected_agent:
                logger.info("SummaryAgent: delegating response to ProsAndConsResponseAgent")
                answer = self.pros_cons_analyst.run(
                    query=query,
                    sql_results=sql_results,
                    understanding=understanding,
                )
                return answer, "type9_pros_cons"

            # ── Fallback Heuristics in case LLM routing is unrecognized ──
            logger.warning(f"SummaryAgent Router: unrecognized LLM selection '{selected_agent}'. Using heuristics.")
            if not sql_results:
                if any(kw in query.lower() for kw in ["explain", "definition", "formula", "meaning", "define"]):
                    answer = self.explainer.run(
                        query=query,
                        retrieved_schemas=retrieved_schemas,
                        sql_results=sql_results,
                    )
                    return answer, "type7_sectioned"
                else:
                    return (
                        "No records were found matching your query. This may indicate "
                        "that the data does not exist for the specified criteria or time "
                        "period — try broadening the filters or adjusting the date range.",
                        "type1_plain",
                    )

            if row_count == 1:
                answer = self.kpi_analyst.run(
                    query=query,
                    sql_results=sql_results,
                    understanding=understanding,
                )
                if "kpi_card" in answer:
                    return answer, "type8_kpi_card"
                else:
                    return answer, "type7_sectioned"

            if any(kw in query.lower() for kw in ["rank", "ranking", "top", "bottom", "highest", "lowest"]):
                answer = self.ranking_analyst.run(
                    query=query,
                    sql_results=sql_results,
                    understanding=understanding,
                )
                return answer, "type4_numbered_ranking"

            if len(columns) >= 3:
                answer = self.tabular_analyst.run(
                    query=query,
                    sql_results=sql_results,
                    understanding=understanding,
                )
                return answer, "type5_table"

            if any(kw in query.lower() for kw in ["pros", "cons", "advantages", "disadvantages", "benefit", "drawback"]):
                answer = self.pros_cons_analyst.run(
                    query=query,
                    sql_results=sql_results,
                    understanding=understanding,
                )
                return answer, "type9_pros_cons"

            # Default fallback format: bullets
            answer = self.bullet_analyst.run(
                query=query,
                sql_results=sql_results,
                understanding=understanding,
            )
            return answer, "type3_bold_bullets"

        except Exception as e:
            logger.error(f"SummaryAgent error: {e}")
            logger.error(traceback.format_exc())
            return f"The query returned {len(sql_results) if sql_results else 0} records.", "type2_bold_metric"

