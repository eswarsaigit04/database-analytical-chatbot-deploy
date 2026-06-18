import json
import pandas as pd

from agents.llm_calls.llm_config import SUMMARY_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load
import traceback


# ── Base prompt (contains {FORMAT_STYLE} and {PERSONALISATION} placeholders) ──
_BASE_PROMPT = load("agent_prompts/analysis/summarize.txt")

# ── Pre-load all 7 markdown style files at import time (avoid repeated I/O) ──
_MARKDOWN_STYLES: dict[str, str] = {
    "type1_plain":            load("agent_prompts/analysis/markdown/type1_plain.txt"),
    "type2_bold_metric":      load("agent_prompts/analysis/markdown/type2_bold_metric.txt"),
    "type3_bold_bullets":     load("agent_prompts/analysis/markdown/type3_bold_bullets.txt"),
    "type4_numbered_ranking": load("agent_prompts/analysis/markdown/type4_numbered_ranking.txt"),
    "type5_table":            load("agent_prompts/analysis/markdown/type5_table.txt"),
    "type6_minimal_narrative":load("agent_prompts/analysis/markdown/type6_minimal_narrative.txt"),
    "type7_sectioned":        load("agent_prompts/analysis/markdown/type7_sectioned.txt"),
}


def _select_markdown_type(
    query_type: str,
    analysis_mode: str,
    has_charts: bool,
    understanding: dict,
    sql_results: list,
) -> str:
    """
    Selects the appropriate markdown format type based on the query context.

    Selection matrix
    ────────────────
    Charts present                       → type6_minimal_narrative
    SIMPLE_QA + single row/SIMPLE        → type2_bold_metric
    SIMPLE_QA + multiple rows            → type3_bold_bullets
    ANALYSIS  + COMPLEX                  → type7_sectioned
    ANALYSIS  + multi-column comparison  → type5_table
    ANALYSIS  + single-metric ranking    → type4_numbered_ranking
    Fallback                             → type2_bold_metric
    """
    # Charts rendered separately — caption only.
    # SQL_AND_PYTHON always produces Plotly charts; has_charts is the runtime
    # confirmation, but analysis_mode acts as a compile-time guarantee.
    if has_charts or analysis_mode == "SQL_AND_PYTHON":
        return "type6_minimal_narrative"

    complexity  = (understanding or {}).get("complexity", "SIMPLE")
    total_rows  = len(sql_results) if sql_results else 0
    num_columns = len(list((sql_results[0] if sql_results else {}).keys()))

    if query_type == "SIMPLE_QA":
        # Single value / count / average
        if total_rows <= 1 or complexity == "SIMPLE":
            return "type2_bold_metric"
        # Multi-row list / filtered records
        return "type3_bold_bullets"

    if query_type == "ANALYSIS":
        # Complex multi-part question → sectioned layout
        if complexity == "COMPLEX":
            return "type7_sectioned"
        # 3+ metric columns → comparison table
        if num_columns >= 3 and total_rows >= 3:
            return "type5_table"
        # Simple ranking with 1–2 metrics
        return "type4_numbered_ranking"

    # Safe fallback for GREET / OOS / ERROR paths that reach this code
    return "type2_bold_metric"


class SummaryAgent:
    """
    Agent 8: Converts raw database results into a concise natural-language
    answer using the appropriate enterprise markdown format.
    """

    def run(
        self,
        query: str,
        sql_results: list,
        understanding: dict,
        org_settings: dict = None,
        query_type: str = "SIMPLE_QA",
        analysis_mode: str = "SQL_ONLY",
        has_charts: bool = False,
    ) -> tuple[str, str]:
        """
        Args:
            query:         Original user question.
            sql_results:   List of row dicts returned from SQL execution.
            understanding: Dict from QueryUnderstandingAgent
                           (keys: intent, entities, metrics, filters, complexity).
            org_settings:  Organisation-level personalisation overrides.
            query_type:    "SIMPLE_QA" | "ANALYSIS" (from Orchestrator routing).
            analysis_mode: "SQL_ONLY" | "SQL_AND_PYTHON" (from Orchestrator).
            has_charts:    True when Plotly charts are being rendered alongside.

        Returns:
            Tuple of (formatted answer string, markdown_type key).
        """
        try:
            if not sql_results:
                return (
                    "No records were found matching your query. This may indicate "
                    "that the data does not exist for the specified criteria or time "
                    "period — try broadening the filters or adjusting the date range.",
                    "type1_plain",
                )

            df = pd.DataFrame(sql_results)

            # Build concise data summary passed to the LLM
            data_summary: dict = {
                "total_rows": len(df),
                "columns":    list(df.columns),
                "sample_rows": df.head(10).to_dict(orient="records"),
            }
            numeric_cols = df.select_dtypes(include="number").columns.tolist()
            if numeric_cols:
                data_summary["numeric_stats"] = df[numeric_cols].describe().to_dict()

            human_prompt = (
                f"User Question: {query}\n\n"
                f"Intent: {understanding.get('intent', '')}\n"
                f"Metrics: {understanding.get('metrics', [])}\n\n"
                f"Data Results:\n{json.dumps(data_summary, indent=2, default=str)}"
            )

            # ── Select the markdown style for this response ───────────────────
            style_key = _select_markdown_type(
                query_type=query_type,
                analysis_mode=analysis_mode,
                has_charts=has_charts,
                understanding=understanding,
                sql_results=sql_results,
            )
            style_block = _MARKDOWN_STYLES[style_key]
            logger.info(f"SummaryAgent: selected markdown style '{style_key}' "
                        f"(query_type={query_type}, complexity="
                        f"{(understanding or {}).get('complexity','?')}, "
                        f"rows={len(sql_results)}, cols={len(df.columns)}, "
                        f"has_charts={has_charts})")

            # ── Build personalisation block from org settings ─────────────────
            settings = org_settings or {}
            personalisation_lines: list[str] = []

            answer_format = settings.get("answer_format")
            if answer_format == "bullets":
                personalisation_lines.append(
                    "FORMAT OVERRIDE: Present the answer as a concise bullet-point "
                    "list using '•' for each bullet, regardless of the active format type."
                )
            elif answer_format == "table":
                personalisation_lines.append(
                    "FORMAT OVERRIDE: If the data supports it, present key findings "
                    "in a markdown table followed by a 1–2 sentence summary."
                )
            elif answer_format == "paragraph":
                personalisation_lines.append(
                    "FORMAT OVERRIDE: Write the answer as one or two clear prose "
                    "paragraphs with no lists or tables."
                )

            custom_instr = settings.get("custom_instructions", "")
            if custom_instr and custom_instr.strip():
                personalisation_lines.append(
                    f"CUSTOM INSTRUCTION: {custom_instr.strip()}"
                )

            personalisation_block = (
                "\n".join(f"- {line}" for line in personalisation_lines)
                if personalisation_lines
                else "(none)"
            )

            # ── Assemble the final system prompt ─────────────────────────────
            system_prompt = (
                _BASE_PROMPT
                .replace("{FORMAT_STYLE}", style_block)
                .replace("{PERSONALISATION}", personalisation_block)
            )

            raw_res, _ = call_global_llm(
                model_name=SUMMARY_AGENT_MODEL,
                system_prompt=system_prompt,
                human_prompt=human_prompt,
                step_name="Summarization",
            )

            answer = raw_res.strip()
            logger.info(f"SummaryAgent: generated answer using '{style_key}' "
                        f"({len(answer)} chars)")
            return answer, style_key

        except Exception as e:
            logger.error(f"SummaryAgent error: {e}")
            logger.error(traceback.format_exc())
            return f"The query returned {len(sql_results)} records.", "type2_bold_metric"
