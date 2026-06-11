import json
from typing import List, Dict

from agents.llm_calls.global_llm_call import call_llm
from utils.logger import logger
import traceback


# =============================================================================
# Prompts for legacy LLM service
# =============================================================================

DECOMPOSE_QUERY_SYSTEM = """
You are an expert Query Decomposer.
Break down the user's question into 2-3 simple, atomic sub-queries that would
help identify the relevant database tables.

- If the user asks a very simple question, return just 1 sub-query.
- If the user asks a complex question, return up to 3 sub-queries that together

Example:
  User: "Show me all invoices for matters handled by John Smith" - return 1 
  User: "How many matters does John Smith have, and what's the total spend on those matters?" - return 2-3 sub-queries like:

Return ONLY a valid JSON list of strings — no markdown, no extra text.
"""

QUERY_UNDERSTANDING_SYSTEM = """
You are an expert data analyst for a Legal SaaS application.
Given a user query and a retrieved database schema, produce a structured
understanding of the request.

Return ONLY a valid JSON object with exactly these keys:
{
    "intent":     "Brief description of what the user wants",
    "entities":   ["list", "of", "main", "entities"],
    "metrics":    ["list", "of", "metrics", "to", "calculate"],
    "filters":    ["list", "of", "filters", "to", "apply"],
    "complexity": "SIMPLE" or "COMPLEX"
}
No markdown, no extra text.
"""

CLASSIFY_QUERY_SYSTEM = """
Classify the given query into exactly one category: SIMPLE_QA or DEEP_ANALYSIS.

- SIMPLE_QA:     Retrieval of specific records, counts, or simple facts.
                 e.g. "Show me matters", "How many invoices?"
- DEEP_ANALYSIS: Trends, patterns, comparisons, or complex investigative questions.
                 e.g. "What is the trend of spend?", "Compare performance across departments", "if the user explicity asks hte plots or visualizations just classify it as deep analysis"

Return ONLY the category name — nothing else.
"""

SUGGEST_VISUALIZATIONS_SYSTEM = """
You are a data visualization expert.
Given a user query and a data sample, suggest 1-3 insightful Plotly charts.

Return ONLY a valid JSON list of objects with this shape:
[
    {
        "title": "Chart Title",
        "type":  "bar" | "line" | "pie" | "scatter",
        "x":     "column_name",
        "y":     "column_name",
        "color": "column_name (optional, omit if not applicable)"
    }
]
No markdown, no extra text.
"""

GENERATE_ANALYSIS_CODE_SYSTEM = """
You are an expert Python data scientist.
Generate a complete, clean, and executable Python script for deep analysis
and visualization based on the user's instructions.

Rules:
- Load data using pd.read_csv() with the exact path provided.
- Perform deep analysis (trends, patterns, or comparisons) matching the query.
- Generate 3-5 beautiful Plotly charts.
- Save each chart as a standalone HTML file in the output directory provided.
- Filenames must be descriptive: e.g. "01_trend_analysis.html".
- Use: fig.write_html(path, include_plotlyjs="cdn", auto_open=False)
- Use ONLY: pandas, plotly, statsmodels, scipy.
- NO print() or console output.

Return ONLY the Python script inside a ```python code block.
"""

EXTRACT_PACKAGES_SYSTEM = """
You are a Python dependency analyzer.
List all required pip-installable packages found in the provided code.
Return ONLY a valid JSON list of package name strings (no versions).
Example: ["pandas", "plotly", "statsmodels"]
No markdown, no extra text.
"""

GENERATE_SQL_SYSTEM = """
You are an expert PostgreSQL developer for a Legal SaaS application.
Convert natural language questions into valid, safe PostgreSQL queries.

Rules:
1. Return ONLY the SQL query — no markdown, no explanations.
2. Use the provided schema context to identify relevant tables and columns.
3. ALWAYS prefix every table name with the schema name 'legal_saas' (e.g., legal_saas.table_name).
4. Ensure the SQL is syntactically correct and executable.
"""

SUMMARIZE_RESULTS_SYSTEM = """
You are a professional data analyst assistant.
Given a user question and the raw database results, provide a concise,
professional natural-language answer based ONLY on the data provided.
If no data was found, politely inform the user.
"""


class LLMService:
    """
    Handles interactions with the LLM for SQL generation and result interpretation.
    """

    # -----------------------------------------------------------------------
    # Private helpers
    # -----------------------------------------------------------------------

    def _parse_json(self, text: str, fallback):
        """Strip optional markdown fences then parse JSON; return fallback on error."""
        text = text.strip()
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()
        try:
            return json.loads(text)
        except Exception as e:
            logger.error(f"Failed to parse JSON from LLM response: {str(e)}")
            logger.debug(f"Raw text that failed parsing: {text}")
            logger.error(traceback.format_exc())
            return fallback

    def _strip_code_fence(self, text: str, lang: str = "") -> str:
        """Remove leading/trailing markdown code fences."""
        text = text.strip()
        fence = f"```{lang}"
        if fence in text:
            text = text.split(fence)[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()
        return text

    # -----------------------------------------------------------------------
    # Public methods
    # -----------------------------------------------------------------------

    def decompose_query(self, query: str) -> List[str]:
        """
        Breaks down a complex user query into 2-3 smaller, searchable sub-queries.
        """
        human_prompt = f"User Question: {query}"
        logger.info(f"Decomposing query: {query}")
        raw = call_llm(DECOMPOSE_QUERY_SYSTEM, human_prompt)
        return self._parse_json(raw, fallback=[query])

    def get_query_understanding(self, query: str, schema_context: str) -> Dict:
        """
        Provides a deep understanding of the query based on the retrieved schema.
        """
        human_prompt = (
            f"### USER QUERY:\n{query}\n\n"
            f"### RETRIEVED SCHEMA:\n{schema_context}"
        )
        logger.info("Getting query understanding from LLM")
        raw = call_llm(QUERY_UNDERSTANDING_SYSTEM, human_prompt)
        return self._parse_json(raw, fallback={"intent": query, "complexity": "SIMPLE"})

    def classify_query(self, query: str, understanding: Dict) -> str:
        """
        Classifies the query as SIMPLE_QA or DEEP_ANALYSIS.
        """
        human_prompt = (
            f"Query: {query}\n"
            f"Understanding: {json.dumps(understanding)}"
        )
        logger.info(f"Classifying query: {query}")
        raw = call_llm(CLASSIFY_QUERY_SYSTEM, human_prompt).upper()
        res = "DEEP_ANALYSIS" if "DEEP_ANALYSIS" in raw else "SIMPLE_QA"
        logger.info(f"LLM classified query as: {res}")
        return res

    def suggest_visualizations(self, query: str, data: List[Dict]) -> List[Dict]:
        """
        Suggests Plotly charts based on the query and retrieved data.
        """
        if not data:
            return []

        human_prompt = (
            f"Query: {query}\n"
            f"Data Sample (first 2 rows): {json.dumps(data[:2], indent=2, default=str)}\n"
            f"Columns: {list(data[0].keys())}"
        )
        raw = call_llm(SUGGEST_VISUALIZATIONS_SYSTEM, human_prompt)
        return self._parse_json(raw, fallback=[])

    def generate_analysis_code(
        self,
        query: str,
        csv_path: str,
        output_dir: str,
        data_sample: str,
        dtypes: Dict,
    ) -> str:
        """
        Generates a Python script for deep analysis and visualization.
        """
        human_prompt = (
            f"User query: {query}\n"
            f"Raw dataset path: {csv_path}\n"
            f"Save charts to: {output_dir}\n\n"
            f"Data sample (head/tail/stats):\n{data_sample}\n\n"
            f"Data types:\n{json.dumps(dtypes, indent=2)}"
        )
        logger.info("Generating analysis code via LLM")
        raw = call_llm(GENERATE_ANALYSIS_CODE_SYSTEM, human_prompt)
        return self._strip_code_fence(raw, lang="python")

    def extract_packages(self, code: str) -> List[str]:
        """
        Extracts required pip packages from the generated code.
        """
        human_prompt = f"Code:\n{code}"
        raw = call_llm(EXTRACT_PACKAGES_SYSTEM, human_prompt)
        return self._parse_json(raw, fallback=["pandas", "plotly", "statsmodels", "scipy"])

    def generate_sql(self, query: str, schema_context: str, user_context: Dict) -> str:
        """
        Generates a PostgreSQL query based on the user's natural language and schema.
        """
        human_prompt = (
            f"### DATABASE SCHEMA CONTEXT:\n{schema_context}\n\n"
            f"User Question: {query}\n"
            f"SQL Query:"
        )
        logger.info("Generating SQL query via LLM")
        raw = call_llm(GENERATE_SQL_SYSTEM, human_prompt)
        sql = self._strip_code_fence(raw, lang="sql")
        logger.debug(f"Generated SQL: {sql}")
        return sql

    def summarize_results(self, query: str, data: List[Dict]) -> str:
        """
        Takes the raw database results and formats them into a natural language answer.
        """
        import pandas as pd
        data = pd.DataFrame(data)
        first_5_rows = data.head(5).to_dict(orient='records')
        length_of_data = len(data)
        last_5_rows = data.tail(5).to_dict(orient='records')

        data = f"""
        First 5 rows of the data:
        {first_5_rows}
        Total number of rows: {length_of_data}
        Last 5 rows of the data:
        {last_5_rows}
        """
        human_prompt = (
            f'A user asked: "{query}"\n\n'
            f"The database returned the following results:\n"
            f"{data}"
        )
        return call_llm(SUMMARIZE_RESULTS_SYSTEM, human_prompt)
