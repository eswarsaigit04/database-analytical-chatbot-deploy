import json
from typing import List, Dict

from agents.llm_calls.global_llm_call import call_llm
from utils.logger import logger
from prompts.loader import load
import traceback


DECOMPOSE_QUERY_SYSTEM        = load("legacy/decompose_query.txt")
QUERY_UNDERSTANDING_SYSTEM    = load("legacy/query_understanding.txt")
CLASSIFY_QUERY_SYSTEM         = load("legacy/classify_query.txt")
SUGGEST_VISUALIZATIONS_SYSTEM = load("legacy/suggest_visualizations.txt")
GENERATE_ANALYSIS_CODE_SYSTEM = load("legacy/generate_analysis_code.txt")
EXTRACT_PACKAGES_SYSTEM       = load("legacy/extract_packages.txt")
GENERATE_SQL_SYSTEM           = load("legacy/generate_sql.txt")
SUMMARIZE_RESULTS_SYSTEM      = load("legacy/summarize_results.txt")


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
