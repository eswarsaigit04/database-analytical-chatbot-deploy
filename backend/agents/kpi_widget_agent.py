from agents.llm_calls.llm_config import SQL_GENERATOR_AGENT_MODEL
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load
import traceback
import json


class KPIWidgetAgent:
    """
    Agent to design and generate a dashboard widget based on user prompt and schema context.
    """

    KPI_CARD_ICONS = [
        "contact", "mail", "message-square", "phone", "users", "book-open", "graduation-cap",
        "library", "pencil", "school", "banknote", "briefcase", "coins", "landmark", "activity",
        "alarm-clock", "calendar-days", "calendar", "clock", "history", "hourglass", "info", "star", "timer", "zap",
        "cross", "heart-pulse", "pill", "thermometer", "building", "id-card", "user-check",
        "user-plus", "archive", "boxes", "clipboard", "layers", "package", "compass", "globe",
        "map-pin", "navigation", "truck", "factory", "hammer", "hard-hat", "settings", "wrench",
        "megaphone", "rss", "share-2", "target", "credit-card", "dollar-sign", "shopping-cart",
        "tag", "trending-up", "handshake", "shopping-bag", "store"
    ]

    def run(self, prompt: str, db_type: str, schema_name: str, schema_context: list) -> dict:
        icons_list = ", ".join(self.KPI_CARD_ICONS)
        system_prompt = load("agents/kpi/widget_runner.txt").format(
            db_type=db_type,
            schema_name=schema_name,
            icons_list=icons_list,
        )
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
                result = {"sql": sql, "type": "kpi_card", "title": "AI KPI Card", "icon": "activity"}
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

        # Compute clean aliases for column names
        x_alias = x_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_") if x_col else "label"
        y_col_clean = y_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_") if (y_col and y_col != "*") else ""
        
        use_distinct = (widget_type in ("line_chart", "bar_chart", "donut_chart", "pie_chart")) and (agg.upper() == "COUNT")
        display_agg = "COUNT(DISTINCT)" if use_distinct else agg

        if agg.upper() == "NONE":
            y_alias = y_col_clean if y_col_clean else "value"
        elif not y_col_clean:
            y_alias = "distinct_count" if use_distinct else agg.lower()
        else:
            y_alias = f"{y_col_clean}_distinct_count" if use_distinct else f"{y_col_clean}_{agg.lower()}"

        if widget_type in ("line_chart", "bar_chart"):
            if agg.upper() == "NONE":
                axis_rules = (
                    f'- X-axis column: "{x_col}"  → alias as "{x_alias}".\n'
                    f'- Y-axis column: "{y_col}"  → alias as "{y_alias}". Do NOT wrap in any aggregation function.\n'
                    f'- DO NOT apply GROUP BY. Simply SELECT the columns directly.\n'
                    f'- ORDER BY "{x_col}" ASC, LIMIT 200.\n'
                    f'- In JSON set: "x_key": "{x_alias}", "y_key": "{y_alias}", "label_key": null, "value_key": null.'
                )
            else:
                agg_func = f'COUNT(DISTINCT "{y_col}")' if use_distinct else f'{agg}("{y_col}")'
                axis_rules = (
                    f'- X-axis column: "{x_col}"  → alias as "{x_alias}".\n'
                    f'- Y-axis column: "{y_col}"  → apply {agg_func}, alias as "{y_alias}".\n'
                    f'- GROUP BY "{x_col}", ORDER BY "{x_col}" ASC, LIMIT 200.\n'
                    f'- In JSON set: "x_key": "{x_alias}", "y_key": "{y_alias}", "label_key": null, "value_key": null.'
                )
        elif widget_type in ("donut_chart", "pie_chart"):
            if agg.upper() == "NONE":
                axis_rules = (
                    f'- Category column: "{x_col}"  → alias as "{x_alias}".\n'
                    f'- Value column:    "{y_col}"  → alias as "{y_alias}". Do NOT wrap in any aggregation function.\n'
                    f'- DO NOT apply GROUP BY. Simply SELECT the columns directly.\n'
                    f'- ORDER BY "{y_alias}" DESC, LIMIT 50.\n'
                    f'- In JSON set: "label_key": "{x_alias}", "value_key": "{y_alias}", "x_key": null, "y_key": null.'
                )
            else:
                agg_func = f'COUNT(DISTINCT "{y_col}")' if use_distinct else f'{agg}("{y_col}")'
                axis_rules = (
                    f'- Category column: "{x_col}"  → alias as "{x_alias}".\n'
                    f'- Value column:    "{y_col}"  → apply {agg_func}, alias as "{y_alias}".\n'
                    f'- GROUP BY "{x_col}", ORDER BY "{y_alias}" DESC, LIMIT 50.\n'
                    f'- In JSON set: "label_key": "{x_alias}", "value_key": "{y_alias}", "x_key": null, "y_key": null.'
                )
        else:  # kpi_card
            metric = y_col or x_col or "*"
            col_expr = "*" if metric == "*" else f'"{metric}"'
            axis_rules = (
                f'- SELECT {agg}({col_expr}) AS value — single scalar row, no GROUP BY.\n'
                f'- In JSON set all axis keys to null: "x_key": null, "y_key": null, "label_key": null, "value_key": null.'
            )

        icons_list = ", ".join(self.KPI_CARD_ICONS)
        system_prompt = load("agents/kpi/widget_builder.txt").format(
            db_type=db_type,
            widget_type=widget_type,
            schema_name=schema_name,
            table_name=table_name,
            axis_rules=axis_rules,
            icons_list=icons_list,
        )
        human_prompt = (
            f"Widget type : {widget_type}\n"
            f"Table       : {schema_name}.{table_name}\n"
            f"X / Category: {x_col}\n"
            f"Y / Metric  : {y_col}\n"
            f"Aggregation : {display_agg}\n\n"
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
