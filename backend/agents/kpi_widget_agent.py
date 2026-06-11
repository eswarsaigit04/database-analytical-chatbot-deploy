from agents.llm_calls.llm_config import SQL_GENERATOR_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
import traceback
import json


class KPIWidgetAgent:
    """
    Agent to design and generate a dashboard widget based on user prompt and schema context.
    """

    def run(self, prompt: str, db_type: str, schema_name: str, schema_context: list) -> dict:
        system_prompt = f"""You are an expert database dashboard designer.
Your task is to analyze the user request and the provided database schema, and generate:
1. A valid SELECT SQL query to fetch the requested metric or chart data.
2. The most appropriate widget type for displaying this data. Must be exactly one of: "kpi_card", "line_chart", "bar_chart", "donut_chart", "data_table".
3. A short, professional title for the widget.

Rules:
1. Return ONLY a valid JSON object. No explanations, no markdown blocks, no comments.
2. The JSON object MUST contain exactly these three keys: "sql", "type", and "title".
3. For PostgreSQL, MySQL, SQLite, etc. always use compatible syntax for {db_type}.
4. If PostgreSQL or MySQL, prefix table names with the schema "{schema_name}" unless SQLite is specified.
5. Example JSON structure:
{{
  "sql": "SELECT count(*) AS total_count FROM {schema_name}.users",
  "type": "kpi_card",
  "title": "Total Users"
}}
"""
        human_prompt = f"""User Request: "{prompt}"
Database Type: {db_type}
Schema: {schema_name}
Schema Context: {json.dumps(schema_context, indent=2)}
"""
        try:
            raw, _ = call_global_llm(
                model_name=SQL_GENERATOR_AGENT_MODEL,
                system_prompt=system_prompt,
                human_prompt=human_prompt,
                step_name="KPI Widget Design",
            )
            raw = raw.strip()
            for fence in ["```json", "```JSON", "```"]:
                if fence in raw:
                    raw = raw.split(fence)[1].split("```")[0]
            raw = raw.strip()

            try:
                result = json.loads(raw)
            except Exception:
                logger.warning(f"Failed to parse JSON response: {raw}. Attempting fallback.")
                sql_match = raw.lower().find("select")
                if sql_match == -1:
                    sql_match = raw.lower().find("with")
                sql = raw[sql_match:] if sql_match != -1 else ""
                result = {"sql": sql, "type": "kpi_card", "title": "AI KPI Card"}
            return result
        except Exception as e:
            logger.error(f"KPIWidgetAgent run failed: {e}")
            logger.error(traceback.format_exc())
            raise

    # ------------------------------------------------------------------
    # NEW — called by /api/dashboard/build-widget
    # Takes structured UI selections → LLM writes SQL + returns axis keys
    # ------------------------------------------------------------------
    def build_from_selections(
        self,
        widget_type: str,
        table_name: str,
        schema_name: str,
        db_type: str,
        x_col: str = "",
        y_col: str = "",
        agg: str = "SUM",
        columns_context: list = None,
    ) -> dict:
        """
        Given the user's UI selections, ask the LLM to produce a full component spec:
          { sql, type, title, x_key, y_key, label_key, value_key }

        The SQL aliases are always 'label' and 'value' so _make_chart_html finds them.
        """
        cols_ctx = json.dumps(columns_context or [], indent=2)

        if widget_type in ("line_chart", "bar_chart"):
            axis_rules = (
                f'- X-axis column: "{x_col}"  → alias as "label".\n'
                f'- Y-axis column: "{y_col}"  → apply {agg}(), alias as "value".\n'
                f'- GROUP BY "{x_col}", ORDER BY "{x_col}" ASC, LIMIT 200.\n'
                f'- In JSON set: "x_key": "label", "y_key": "value", "label_key": null, "value_key": null.'
            )
        elif widget_type == "donut_chart":
            axis_rules = (
                f'- Category column: "{x_col}"  → alias as "label".\n'
                f'- Value column:    "{y_col}"  → apply {agg}(), alias as "value".\n'
                f'- GROUP BY "{x_col}", ORDER BY value DESC, LIMIT 50.\n'
                f'- In JSON set: "label_key": "label", "value_key": "value", "x_key": null, "y_key": null.'
            )
        else:  # kpi_card
            metric = y_col or x_col or "*"
            col_expr = "*" if metric == "*" else f'"{metric}"'
            axis_rules = (
                f'- SELECT {agg}({col_expr}) AS value — single scalar row, no GROUP BY.\n'
                f'- In JSON set all axis keys to null: "x_key": null, "y_key": null, "label_key": null, "value_key": null.'
            )

        system_prompt = f"""You are an expert SQL writer for {db_type} databases.

The user has selected specific columns for a dashboard widget. Generate a complete component specification as a single JSON object.

REQUIRED JSON KEYS (every key must be present, use null where not applicable):
  "sql"       — valid {db_type} SELECT statement
  "type"      — exactly "{widget_type}"
  "title"     — short professional widget title (4–8 words)
  "x_key"     — SQL column alias for X-axis, or null
  "y_key"     — SQL column alias for Y-axis, or null
  "label_key" — SQL column alias for donut slice labels, or null
  "value_key" — SQL column alias for donut slice values, or null

AXIS RULES (follow exactly):
{axis_rules}

SQL RULES:
- Schema-qualify the table: "{schema_name}"."{table_name}"
- Double-quote all column and table identifiers.
- Return ONLY the JSON object — no markdown fences, no commentary.
"""
        human_prompt = (
            f"Widget type : {widget_type}\n"
            f"Table       : {schema_name}.{table_name}\n"
            f"X / Category: {x_col}\n"
            f"Y / Metric  : {y_col}\n"
            f"Aggregation : {agg}\n\n"
            f"Available columns:\n{cols_ctx}"
        )

        try:
            raw, _ = call_global_llm(
                model_name=SQL_GENERATOR_AGENT_MODEL,
                system_prompt=system_prompt,
                human_prompt=human_prompt,
                step_name="Widget Build from Selections",
            )
            raw = raw.strip()
            for fence in ["```json", "```JSON", "```"]:
                if fence in raw:
                    raw = raw.split(fence)[1].split("```")[0]
            raw = raw.strip()

            result = json.loads(raw)
            logger.info(f"[build_from_selections] widget={widget_type} table={table_name} → {result}")
            return result
        except Exception as e:
            logger.error(f"KPIWidgetAgent.build_from_selections failed: {e}")
            logger.error(traceback.format_exc())
            raise
