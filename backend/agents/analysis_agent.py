import os

from agents.llm_calls.llm_config import ANALYSIS_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json
import pandas as pd
from pathlib import Path

from tools.code_executor import CodeExecutor
from agents.python_critic_agent import PythonCriticAgent


ANALYSIS_CODE_SYSTEM = """
You are an expert Python data scientist.

Generate a Python analysis script. The following variables are ALREADY defined at the
top of the script — DO NOT redefine or reassign them:
  csv_path   : str  — absolute path to the CSV file
  output_dir : str  — absolute path where chart HTML files must be saved
  df         : pd.DataFrame — the data, already loaded from csv_path

Start your code AFTER these pre-defined variables. Your code should:
- Perform analysis that directly answers the user's question (trends, patterns, comparisons)
- Create 1-4 beautiful Plotly charts based on the user's query
- ONLY use these libraries: pandas, plotly, scipy, statsmodels, numpy
- NO import statements (already imported), NO print() statements, NO path definitions
- Handle missing/null values gracefully

STRICT CHART STYLING & RESPONSIVENESS RULES:
1. Do NOT set a 'title' in Plotly figure constructors — omit it entirely. The frontend
   already shows the title in a card header; a duplicate title wastes space.
2. Transparent background: fig.update_layout(paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)')
3. Minimal margins: fig.update_layout(margin=dict(l=15, r=15, t=15, b=15))
4. Auto-sizing: fig.update_layout(autosize=True)
5. Pie/donut legends at bottom: fig.update_layout(legend=dict(orientation="h", yanchor="bottom", y=-0.2, xanchor="center", x=0.5))
6. Save each chart:
   fig.write_html(os.path.join(output_dir, "01_chart_name.html"),
                  include_plotlyjs="cdn", full_html=False, auto_open=False,
                  config={"responsive": True, "displayModeBar": False})
7. Filenames must be descriptive, e.g. "01_revenue_trend.html".

Return ONLY the analysis body (no imports, no path variables) inside a ```python code block.
"""


class AnalysisAgent:
    """
    Agent 10: For SQL_AND_PYTHON analysis path.

    Steps:
      1. Receives SQL results already fetched
      2. Saves results to a session CSV
      3. Asks LLM to generate Python analysis + Plotly visualization code
      4. Executes the code using CodeExecutor
      5. Returns paths to generated HTML charts + error info if any
    """

    def __init__(self):
        self.critic = PythonCriticAgent()

    def run(
        self,
        query: str,
        sql_results: list,
        working_dir: str
    ) -> dict:
        """
        Args:
            query: Original user question.
            sql_results: List of row dicts from SQL execution.
            working_dir: Session-scoped directory for CSV and chart output.

        Returns:
            {
                "success": bool,
                "charts": [str],  # list of raw HTML strings
                "error": str or None
            }
        """
        if not sql_results:
            return {"success": False, "charts": [], "error": "No data available for analysis."}

        try:
            working_path = Path(working_dir).resolve()
            working_path.mkdir(parents=True, exist_ok=True)

            # ------------------------------------------------------------------
            # Step 1: Save SQL results to CSV
            # ------------------------------------------------------------------
            df = pd.DataFrame(sql_results)
            csv_path = working_path / "raw_data.csv"
            df.to_csv(csv_path, index=False)
            logger.info(f"AnalysisAgent: Saved {len(df)} rows to {csv_path}")

            # ------------------------------------------------------------------
            # Step 2: Prepare chart output directory
            # ------------------------------------------------------------------
            charts_dir = working_path / "charts"
            charts_dir.mkdir(exist_ok=True)

            # ------------------------------------------------------------------
            # Step 3: Build data context for LLM
            # ------------------------------------------------------------------
            data_sample = df.head(10).to_csv(index=False)
            dtypes = {str(k): str(v) for k, v in df.dtypes.items()}
            row_count = len(df)
            columns = list(df.columns)

            # Hardcoded prefix injected into every script so the LLM never has to
            # write path literals (weak free models often truncate or corrupt them).
            code_prefix = (
                "import os\n"
                "import pandas as pd\n"
                "import plotly.express as px\n"
                "import plotly.graph_objects as go\n"
                "import numpy as np\n\n"
                f"csv_path   = r\"{str(csv_path)}\"\n"
                f"output_dir = r\"{str(charts_dir)}\"\n"
                "os.makedirs(output_dir, exist_ok=True)\n\n"
                "df = pd.read_csv(csv_path)\n\n"
                "# --- analysis body generated by LLM below ---\n"
            )

            human_prompt = (
                f"User Query: {query}\n\n"
                f"Dataset info:\n"
                f"  Rows: {row_count}\n"
                f"  Columns: {columns}\n"
                f"  Data types: {json.dumps(dtypes)}\n\n"
                f"Data sample (first 10 rows):\n{data_sample}\n\n"
                f"Remember: csv_path, output_dir, and df are already defined. "
                f"Write ONLY the analysis body."
            )

            # ------------------------------------------------------------------
            # Step 4 & 5: Generate, Execute, and Critic-Validate Python code
            # ------------------------------------------------------------------
            # Outer loop = critic-driven regeneration (max 2 attempts).
            # Inner loop = exec-error retries (max 3 attempts).
            # Both exec errors AND critic feedback are fed back to the LLM
            # via the same prompt-extension mechanism.
            # ------------------------------------------------------------------
            MAX_CRITIC_ATTEMPTS = 2
            MAX_EXEC_RETRIES    = 3

            packages = ["pandas", "plotly", "scipy", "statsmodels", "numpy"]
            code = ""
            stdout = ""
            last_error = None
            critic_feedback = None
            critic_approved = False
            success = False

            for critic_attempt in range(MAX_CRITIC_ATTEMPTS):
                logger.info(
                    f"AnalysisAgent: Critic Loop Attempt "
                    f"{critic_attempt + 1}/{MAX_CRITIC_ATTEMPTS}"
                )

                # ----- Inner loop: generate + execute (retry on exec error) -----
                success    = False
                last_error = None
                for attempt in range(MAX_EXEC_RETRIES):
                    logger.info(
                        f"AnalysisAgent: Code Gen "
                        f"Critic={critic_attempt + 1} Exec={attempt + 1}"
                    )

                    attempt_prompt = human_prompt
                    # Append exec-error feedback if any
                    if attempt > 0 and last_error:
                        attempt_prompt += (
                            f"\n\nPrevious Code Attempt:\n```python\n{code}\n```\n\n"
                            f"Execution Error:\n{last_error}\n\n"
                            f"Please FIX the Python code to resolve the above error. "
                            f"Return ONLY the corrected Python script inside a ```python block."
                        )
                    # Otherwise, on a fresh exec retry from a critic-rejection, append critic feedback
                    elif critic_attempt > 0 and critic_feedback and attempt == 0:
                        attempt_prompt += (
                            f"\n\nPrevious Code Attempt:\n```python\n{code}\n```\n\n"
                            f"Reviewer Feedback (the previous analysis did NOT satisfy the user's question):\n"
                            f"{critic_feedback}\n\n"
                            f"Please RE-WRITE the Python script to address every point of the reviewer feedback. "
                            f"Return ONLY the corrected Python script inside a ```python block."
                        )

                    raw_code, _ = call_global_llm(
                        model_name=ANALYSIS_AGENT_MODEL,
                        system_prompt=ANALYSIS_CODE_SYSTEM,
                        human_prompt=attempt_prompt,
                        step_name="Python Analysis Generation"
                    )
                    logger.info(
                        f"AnalysisAgent: Raw code generated "
                        f"(Critic={critic_attempt + 1} Exec={attempt + 1})"
                    )

                    # Strip markdown fences
                    raw_code = raw_code.strip()
                    for fence in ["```python", "```"]:
                        if fence in raw_code:
                            parts = raw_code.split(fence)
                            if len(parts) > 1:
                                raw_code = parts[1].split("```")[0]
                    code = code_prefix + raw_code.strip()

                    logger.info("AnalysisAgent: Analysis code generated, executing...")
                    success, msg, stdout = CodeExecutor.execute(
                        code=code,
                        packages=packages,
                        working_dir=str(working_path),
                    )

                    if success:
                        last_error = None
                        break
                    last_error = msg
                    logger.warning(
                        f"AnalysisAgent: Code execution failed (exec attempt "
                        f"{attempt + 1}) — {msg}"
                    )

                if not success:
                    logger.error(
                        f"AnalysisAgent: Code execution failed after "
                        f"{MAX_EXEC_RETRIES} attempts."
                    )
                    return {"success": False, "charts": [], "error": last_error}

                # ----- Critic validation on the executed code -----
                chart_filenames = sorted(p.name for p in charts_dir.glob("*.html"))
                verdict = self.critic.run(
                    query=query,
                    sql_results=sql_results,
                    generated_code=code,
                    chart_filenames=chart_filenames,
                    execution_stdout=stdout or "",
                )
                if verdict.get("approved"):
                    logger.info(
                        f"AnalysisAgent: Python Critic APPROVED on attempt "
                        f"{critic_attempt + 1}"
                    )
                    critic_approved = True
                    break

                critic_feedback = (
                    verdict.get("feedback")
                    or "The analysis did not satisfy the user query."
                )
                logger.warning(
                    f"AnalysisAgent: Python Critic REJECTED "
                    f"(attempt {critic_attempt + 1}): {critic_feedback[:200]}"
                )

                # Clear previous charts before regeneration so we don't mix old + new
                for f in charts_dir.glob("*.html"):
                    try:
                        f.unlink()
                    except Exception:
                        pass

            if not critic_approved:
                logger.warning(
                    "AnalysisAgent: Python Critic did not approve within max "
                    "attempts; returning last generated charts."
                )

            # ------------------------------------------------------------------
            # Step 6: Collect generated HTML charts
            # ------------------------------------------------------------------
            charts = []
            for html_file in sorted(charts_dir.glob("*.html")):
                with open(html_file, "r", encoding="utf-8") as f:
                    charts.append(f.read())

            logger.info(f"AnalysisAgent: Successfully generated {len(charts)} charts.")
            return {"success": True, "charts": charts, "error": None}

        except Exception as e:
            logger.error(f"AnalysisAgent error: {e}")
            logger.error(traceback.format_exc())
            return {"success": False, "charts": [], "error": str(e)}
