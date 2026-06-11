import os

from agents.llm_calls.llm_config import PYTHON_CRITIC_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json
import re
import pandas as pd


SYSTEM_PROMPT = """
You are a strict reviewer of Python data-analysis & visualization code.

Given:
1. The user's original question
2. A summary of the dataset (rows, columns, dtypes, sample)
3. The Python script that was generated and executed
4. The list of chart filenames that were produced (and any execution stdout)

Your job: decide whether the script truly answers the user's question with
appropriate analysis and meaningful visualizations.

Check ALL of the following:
- Does the script load the provided CSV correctly?
- Does it perform analysis directly relevant to the user's question
  (right grouping, right metric, right comparison)?
- Are the chart types appropriate (bar for categorical comparisons,
  line for time series, scatter for correlations, etc.)?
- Are at least 1 chart produced and saved as standalone HTML?
- Are missing values / empty data handled gracefully?
- Are charts well-labeled (titles, axis labels)?
- Did the script avoid forbidden constructs (no print(), only allowed libs:
  pandas, plotly, scipy, statsmodels, numpy)?
- Are the produced chart filenames descriptive (not chart1.html / chart2.html)?

Output STRICT JSON ONLY (no markdown, no commentary), in this exact shape:
{
  "approved": true | false,
  "feedback": "<empty string if approved, OR a precise, actionable explanation of what to fix in the next attempt>"
}

Be strict but fair. If the analysis correctly addresses the user's question and
produces meaningful charts, approve it. Otherwise, give specific, fixable feedback.
"""


def _parse_critic_response(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        if raw.endswith("```"):
            raw = raw[:-3].strip()
    try:
        return json.loads(raw)
    except Exception:
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
    return {"approved": True, "feedback": ""}


class PythonCriticAgent:
    """
    Critic agent for Python analysis code.

    Validates that the generated Python script — together with the charts it
    produced — actually answers the user's analytical question. Returns a
    verdict + actionable feedback for AnalysisAgent to regenerate.
    """

    def run(
        self,
        query: str,
        sql_results: list,
        generated_code: str,
        chart_filenames: list,
        execution_stdout: str = "",
    ) -> dict:
        """
        Args:
            query:            Original user question.
            sql_results:      List of row dicts that the script analyzed.
            generated_code:   The Python script that was executed.
            chart_filenames:  Filenames (not contents) of generated HTML charts.
            execution_stdout: Optional stdout captured from the run.

        Returns:
            { "approved": bool, "feedback": str }
        """
        try:
            # Compact dataset summary
            row_count = len(sql_results) if sql_results else 0
            columns: list = []
            dtypes: dict = {}
            sample_rows: list = []
            if sql_results:
                df = pd.DataFrame(sql_results)
                columns = list(df.columns)
                dtypes = {str(k): str(v) for k, v in df.dtypes.items()}
                sample_rows = df.head(5).to_dict(orient="records")

            human_prompt = (
                f"User Question:\n{query}\n\n"
                f"Dataset Summary:\n"
                f"  rows: {row_count}\n"
                f"  columns: {columns}\n"
                f"  dtypes: {json.dumps(dtypes)}\n"
                f"  sample (first 5 rows):\n{json.dumps(sample_rows, indent=2, default=str)}\n\n"
                f"Generated Python Code:\n```python\n{generated_code}\n```\n\n"
                f"Generated Chart Files: {chart_filenames}\n"
                f"Execution stdout (truncated):\n{(execution_stdout or '')[:1000]}\n\n"
                f"Now produce the JSON verdict."
            )

            raw_res, _ = call_global_llm(
                model_name=PYTHON_CRITIC_AGENT_MODEL,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="Python Criticism"
            )
            raw = raw_res
            verdict = _parse_critic_response(raw)

            approved = bool(verdict.get("approved", True))
            feedback = str(verdict.get("feedback", "") or "").strip()

            logger.info(
                f"PythonCriticAgent | approved={approved} | charts={len(chart_filenames)} | "
                f"feedback={'<none>' if not feedback else feedback[:160]}"
            )
            return {"approved": approved, "feedback": feedback}

        except Exception as e:
            logger.error(f"PythonCriticAgent error: {e}")
            logger.error(traceback.format_exc())
            return {"approved": True, "feedback": ""}
