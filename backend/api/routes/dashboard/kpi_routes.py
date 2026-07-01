from flask import jsonify, request, g
from auth.routes import require_auth
from utils.logger import logger
from agents.kpi_widget_agent import KPIWidgetAgent
from . import dashboard_blueprint
from .schema_helpers import _get_schema_tables, _qualify_table, _sanitize_ident
from .executor import _execute_component
import time
import re

kpi_agent = KPIWidgetAgent()


@dashboard_blueprint.route("/api/dashboard/build-widget", methods=["POST"])
@require_auth
def build_widget():
    """
    POST /api/dashboard/build-widget
    Body: { db_id, db_type, schema_name, widget_type, table_name, x_col, y_col, agg }

    Flow:
      1. Fetch column metadata for the chosen table
      2. Call KPIWidgetAgent.build_from_selections → get { sql, type, title, x_key, y_key, ... }
      3. Pass that component spec into _execute_component → rendered result
      4. Return { success, component }
    """
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    db_id       = data.get("db_id", "")
    db_type     = data.get("db_type", "postgresql").lower()
    if db_type == "postgres":
        db_type = "postgresql"
    schema_name = data.get("schema_name", "public")
    widget_type = data.get("widget_type", "bar_chart")
    table_name  = data.get("table_name", "")
    x_col       = data.get("x_col", "")
    y_col       = data.get("y_col", "")
    agg         = data.get("agg", "SUM").upper()
    icon        = data.get("icon")
    interval    = data.get("interval", 5)
    join_info   = data.get("join_info")

    if not db_id or not table_name:
        return jsonify({"success": False, "message": "db_id and table_name are required"}), 400

    logger.info(
        f"[build-widget] type={widget_type} table={table_name} "
        f"x={x_col} y={y_col} agg={agg} db={db_id} join_info={join_info}"
    )

    try:
        # 1. Fetch column metadata for context
        tables = _get_schema_tables(org_id, db_id)
        target = next((t for t in tables if t.get("table_name") == table_name), None)
        columns_context = target.get("columns", []) if target else []

        if widget_type == "kpi_card":
            # Bypass LLM and use local query generator
            if db_type == "mysql":
                from .custom_queries.custom_mysql import kpi_query_generator
            else:
                from .custom_queries.custom_postgres import kpi_query_generator

            sql = kpi_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                column_name=y_col or "*",
                agg=agg,
                join_info=join_info
            )
            # Create a user friendly title
            title_col = y_col if (y_col and y_col != "*") else "All Rows"
            title = f"{agg.capitalize()} of {title_col}"
            
            comp_id = f"custom_{int(time.time() * 1000)}"
            comp = {
                "id":          comp_id,
                "type":        "kpi_card",
                "title":       title,
                "size":        "small",
                "_sql":        sql,
                "x_key":       None,
                "y_key":       None,
                "label_key":   None,
                "value_key":   "value",
                "icon":        icon or "activity",
            }
        elif widget_type == "bar_chart":
            # Bypass LLM and use local query generator for bar chart
            if db_type == "mysql":
                from .custom_queries.custom_mysql import bar_chart_query_generator
            else:
                from .custom_queries.custom_postgres import bar_chart_query_generator

            spec = bar_chart_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                x_col=x_col,
                y_col=y_col or "*",
                agg=agg,
                join_info=join_info
            )
            comp_id = f"custom_{int(time.time() * 1000)}"
            comp = {
                "id":          comp_id,
                "type":        "bar_chart",
                "title":       spec["title"],
                "size":        "medium",
                "_sql":        spec["sql"],
                "x_key":       spec["x_key"],
                "y_key":       spec["y_key"],
                "label_key":   None,
                "value_key":   None,
                "icon":        None,
                "cleaning_config": {"max_categorical_cardinality": 999999},
            }
        elif widget_type == "histogram":
            # Bypass LLM and use local query generator for histogram
            if db_type == "mysql":
                from .custom_queries.custom_mysql import histogram_query_generator
            else:
                from .custom_queries.custom_postgres import histogram_query_generator

            try:
                interval_val = float(interval)
                if interval_val <= 0: interval_val = 5.0
            except (ValueError, TypeError):
                interval_val = 5.0

            effective_y = y_col if (y_col and y_col != "*") else None
            spec = histogram_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                col_name=x_col,
                interval=interval_val,
                y_col=effective_y,
                agg=agg,
                join_info=join_info
            )
            comp_id = f"custom_{int(time.time() * 1000)}"
            comp = {
                "id":          comp_id,
                "type":        "histogram",
                "title":       spec["title"],
                "size":        "medium",
                "_sql":        spec["sql"],
                "x_key":       spec["x_key"],
                "y_key":       spec["y_key"],
                "x_label":     x_col,
                "y_label":     f"{agg.capitalize()} of {effective_y}" if effective_y and agg.upper() != "COUNT" else "Frequency",
                "label_key":   None,
                "value_key":   None,
                "icon":        None,
                "cleaning_config": {"max_categorical_cardinality": 999999},
            }
        elif widget_type == "line_chart":
            # Bypass LLM and use local query generator for line chart
            if db_type == "mysql":
                from .custom_queries.custom_mysql import line_chart_query_generator
            else:
                from .custom_queries.custom_postgres import line_chart_query_generator

            spec = line_chart_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                x_col=x_col,
                y_col=y_col or "*",
                agg=agg,
                join_info=join_info
            )
            comp_id = f"custom_{int(time.time() * 1000)}"
            comp = {
                "id":          comp_id,
                "type":        "line_chart",
                "title":       spec["title"],
                "size":        "medium",
                "_sql":        spec["sql"],
                "x_key":       spec["x_key"],
                "y_key":       spec["y_key"],
                "label_key":   None,
                "value_key":   None,
                "icon":        None,
            }
        elif widget_type == "multi_line_chart":
            # Multi line chart query generator
            y_cols_config = data.get("y_cols_config", [])
            if not x_col or not y_cols_config or len(y_cols_config) < 2:
                return jsonify({"success": False, "message": "x_col and at least 2 aggregated y_cols are required for multi line chart"}), 400

            if db_type == "mysql":
                from .custom_queries.custom_mysql import multi_line_chart_query_generator
            else:
                from .custom_queries.custom_postgres import multi_line_chart_query_generator

            spec = multi_line_chart_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                x_col=x_col,
                y_cols_config=y_cols_config,
                join_info=join_info
            )
            comp_id = f"custom_{int(time.time() * 1000)}"
            comp = {
                "id":          comp_id,
                "type":        "multi_line_chart",
                "title":       spec["title"],
                "size":        "medium",
                "_sql":        spec["sql"],
                "x_key":       spec["x_key"],
                "y_keys":      spec["y_keys"],
                "y_keys_secondary": spec.get("y_keys_secondary", []),
                "label_key":   None,
                "value_key":   None,
                "icon":        None,
            }
        elif widget_type == "scatter_chart":
            # Simple query generator for scatter chart (no aggregation, just raw X and Y)
            if join_info:
                if db_type == "mysql":
                    from .custom_queries.custom_mysql import join_tables
                else:
                    from .custom_queries.custom_postgres import join_tables
                table_ref = join_tables(schema_name, join_info)
            else:
                table_ref = _qualify_table(table_name, schema_name, db_type)
            quoted_x = _quote_ident(x_col, db_type) if x_col else ""
            quoted_y = _quote_ident(y_col, db_type) if y_col else ""

            if not quoted_x or not quoted_y:
                return jsonify({"success": False, "message": "Both x_col and y_col are required for a scatter chart"}), 400

            sanitized_x = _sanitize_ident(x_col)
            sanitized_y = _sanitize_ident(y_col)
            alias_x = f"`{sanitized_x}`" if db_type == "mysql" else f'"{sanitized_x}"'
            alias_y = f"`{sanitized_y}`" if db_type == "mysql" else f'"{sanitized_y}"'
            sql = f"SELECT {quoted_x} AS {alias_x}, {quoted_y} AS {alias_y} FROM {table_ref} LIMIT 1000"
            title = f"{x_col} vs {y_col} Scatter Plot"
            comp_id = f"custom_{int(time.time() * 1000)}"
            comp = {
                "id":          comp_id,
                "type":        "scatter_chart",
                "title":       title,
                "size":        "medium",
                "_sql":        sql,
                "x_key":       x_col,
                "y_key":       y_col,
                "label_key":   None,
                "value_key":   None,
                "icon":        None,
            }
        elif widget_type in ("donut_chart", "pie_chart"):
            # Bypass LLM and use local query generator for donut/pie chart
            if db_type == "mysql":
                from .custom_queries.custom_mysql import pie_chart_query_generator
            else:
                from .custom_queries.custom_postgres import pie_chart_query_generator

            spec = pie_chart_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                x_col=x_col,
                y_col=y_col or "*",
                agg=agg,
                join_info=join_info
            )
            comp_id = f"custom_{int(time.time() * 1000)}"
            comp = {
                "id":          comp_id,
                "type":        widget_type,
                "title":       spec["title"],
                "size":        "medium",
                "_sql":        spec["sql"],
                "x_key":       None,
                "y_key":       None,
                "label_key":   spec["label_key"],
                "value_key":   spec["value_key"],
                "icon":        None,
            }
        else:
            return jsonify({"success": False, "message": f"Unsupported widget type: {widget_type}"}), 400

        if not comp["_sql"]:
            return jsonify({"success": False, "message": "SQL query was not generated"}), 500

        # 4. Execute and render
        rendered = _execute_component(
            comp, db_id, org_id=org_id, db_type=db_type, schema_name=schema_name
        )
        return jsonify({"success": True, "component": rendered}), 200

    except Exception as e:
        logger.error(f"[build-widget] error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


@dashboard_blueprint.route("/api/dashboard/ai-widget", methods=["POST"])
@require_auth
def generate_ai_widget():
    """
    POST /api/dashboard/ai-widget
    Body: { db_id, db_type, schema_name, prompt }
    Returns JSON: { success, widget: { sql, type, title } }
    """
    data = request.get_json() or {}
    org_id = getattr(g, "org_id", None) or data.get("org_id", "default")
    db_id = data.get("db_id", "")
    db_type = data.get("db_type", "postgresql")
    schema_name = data.get("schema_name", "public")
    prompt = data.get("prompt", "")

    if not db_id or not prompt:
        return jsonify({"success": False, "message": "db_id and prompt are required"}), 400

    try:
        tables = _get_schema_tables(org_id, db_id)
        schema_context = [
            {
                "table_name": t.get("table_name"),
                "description": t.get("table_details", {}).get("description", "") if isinstance(t.get("table_details"), dict) else "",
                "columns": [
                    {"name": col.get("name"), "type": col.get("type"), "description": col.get("description")}
                    for col in t.get("columns", [])
                ],
            }
            for t in tables
        ]
        widget_config = kpi_agent.run(prompt, db_type, schema_name, schema_context)
        return jsonify({"success": True, "widget": widget_config}), 200

    except Exception as e:
        logger.error(f"[ai-widget] error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500



def _quote_ident(name: str, db_type: str) -> str:
    sanitized = _sanitize_ident(name)
    if "." in sanitized:
        parts = sanitized.split(".")
        if db_type == "mysql":
            return ".".join(f"`{p}`" for p in parts)
        else:
            return ".".join(f'"{p}"' for p in parts)
    if db_type == "mysql":
        return f"`{sanitized}`"
    else:
        return f'"{sanitized}"'


def _build_condition_sql(cond: dict, db_type: str) -> str:
    col_name = cond.get("columnName")
    if not col_name:
        return ""
    q_col = _quote_ident(col_name, db_type)
    
    is_range = bool(cond.get("isRange", False))
    col_type = cond.get("type", "text")
    
    def escape_val(v):
        if v is None:
            return ""
        v_str = str(v).replace("'", "''")
        if len(v_str) == 16 and v_str[10] == 'T':  # ISO datetime: YYYY-MM-DDTHH:MM
            v_str = v_str.replace('T', ' ') + ':00'
        elif 'T' in v_str:
            v_str = v_str.replace('T', ' ')
        return v_str

    if is_range:
        val_min = cond.get("valueMin")
        val_max = cond.get("valueMax")
        if val_min is None or val_max is None:
            return ""
        
        if col_type == "numeric":
            try:
                float(val_min)
                float(val_max)
                return f"{q_col} BETWEEN {val_min} AND {val_max}"
            except ValueError:
                return f"{q_col} BETWEEN '{escape_val(val_min)}' AND '{escape_val(val_max)}'"
        else:
            return f"{q_col} BETWEEN '{escape_val(val_min)}' AND '{escape_val(val_max)}'"
    else:
        op = cond.get("operator", "=")
        if op not in ("=", "<", ">", "<=", ">=", "!=", "LIKE"):
            op = "="
            
        val = cond.get("value")
        if val is None:
            return ""
            
        if col_type == "numeric":
            try:
                float(val)
                return f"{q_col} {op} {val}"
            except ValueError:
                return f"{q_col} {op} '{escape_val(val)}'"
        else:
            return f"{q_col} {op} '{escape_val(val)}'"


@dashboard_blueprint.route("/api/dashboard/build-custom-table", methods=["POST"])
@require_auth
def build_custom_table():
    """
    POST /api/dashboard/build-custom-table
    Body: { db_id, db_type, schema_name, table_name, columns, conditions,
            agg_mode?, agg_col?, agg_func?, join_info? }
    """
    data = request.get_json() or {}
    org_id = getattr(g, "org_id", None) or data.get("org_id", "default")
    db_id = data.get("db_id", "")
    db_type = data.get("db_type", "postgresql").lower()
    if db_type == "postgres":
        db_type = "postgresql"
    schema_name = data.get("schema_name", "public")
    table_name = data.get("table_name", "")
    columns = data.get("columns", [])
    conditions = data.get("conditions", [])
    agg_mode = bool(data.get("agg_mode", False))
    agg_col = data.get("agg_col", "")
    agg_func = data.get("agg_func", "COUNT")
    agg_col_is_categorical = bool(data.get("agg_col_is_categorical", False))
    join_info = data.get("join_info")

    if not db_id or not table_name:
        return jsonify({"success": False, "message": "db_id and table_name are required"}), 400

    logger.info(
        f"[build-custom-table] table={table_name} "
        f"columns={columns} conditions={conditions} "
        f"agg_mode={agg_mode} agg_col={agg_col} agg_func={agg_func} db={db_id} db_type={db_type} join_info={join_info}"
    )

    try:
        if agg_mode:
            # ── Aggregation mode: single agg_func(agg_col) ────────────────────
            if db_type == "mysql":
                from .custom_queries.custom_mysql import table_agg_query_generator as mysql_table_agg
                sql = mysql_table_agg(
                    table_name=table_name,
                    schema_name=schema_name,
                    agg_col=agg_col,
                    agg_func=agg_func,
                    is_categorical=agg_col_is_categorical,
                    join_info=join_info
                )
            else:
                from .custom_queries.custom_postgres import table_agg_query_generator
                sql = table_agg_query_generator(
                    table_name=table_name,
                    schema_name=schema_name,
                    agg_col=agg_col,
                    agg_func=agg_func,
                    is_categorical=agg_col_is_categorical,
                    join_info=join_info
                )
            title = f"{agg_func}({agg_col or '*'}) — {table_name}"
        else:
            # ── Normal column-select mode ──────────────────────────────────────
            if db_type == "mysql":
                from .custom_queries.custom_mysql import table_query_generator
                sql = table_query_generator(
                    table_name=table_name,
                    schema_name=schema_name,
                    columns=columns,
                    conditions=conditions,
                    join_info=join_info
                )
            else:
                from .custom_queries.custom_postgres import table_query_generator
                sql = table_query_generator(
                    table_name=table_name,
                    schema_name=schema_name,
                    columns=columns,
                    conditions=conditions,
                    join_info=join_info
                )
            title = f"{table_name} Custom Table"

        comp_id = f"custom_{int(time.time() * 1000)}"
        comp = {
            "id": comp_id,
            "type": "data_table",
            "title": title,
            "size": "medium",
            "_sql": sql,
            "table_columns": columns if (columns and columns != ["*"] and not agg_mode) else [],
            "_skip_strip_limits": True,
        }

        rendered = _execute_component(
            comp, db_id, org_id=org_id, db_type=db_type, schema_name=schema_name
        )

        return jsonify({"success": True, "component": rendered}), 200

    except Exception as e:
        logger.error(f"[build-custom-table] error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


@dashboard_blueprint.route("/api/dashboard/eligible-columns", methods=["POST"])
@require_auth
def get_eligible_columns():
    """
    POST /api/dashboard/eligible-columns
    Body: { db_id, db_type, schema_name, table_name, widget_type }
    """
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    db_id       = data.get("db_id", "")
    db_type     = data.get("db_type", "postgresql").lower()
    if db_type == "postgres":
        db_type = "postgresql"
    schema_name = data.get("schema_name", "public")
    widget_type = data.get("widget_type", "bar_chart")
    table_name  = data.get("table_name", "")

    if not db_id or not table_name:
        return jsonify({"success": False, "message": "db_id and table_name are required"}), 400

    try:
        tables = _get_schema_tables(org_id, db_id)
        target = next((t for t in tables if t.get("table_name") == table_name), None)
        if not target:
            return jsonify({
                "success": True,
                "x_axis_eligible": [],
                "y_axis_eligible": []
            })

        total_rows = target.get("table_details", {}).get("total_rows", 0)
        columns = target.get("columns", [])

        # Layer 1: Apply Global Filters
        unsupported_types = {"bytea", "blob", "binary", "varbinary", "image", "bit varying"}
        sensitive_keywords = {"password", "passwd", "token", "secret", "session", "salt", "credential", "ssn", "cvv"}

        l1_columns = []
        for col in columns:
            col_name = col.get("name", "")
            col_type = str(col.get("type", "")).lower()
            null_count = col.get("null_count", 0)

            # 1. Exclude 100% null columns
            if total_rows > 0 and null_count is not None and null_count >= total_rows:
                continue

            # 2. Exclude unsupported types
            if any(ut in col_type for ut in unsupported_types):
                continue

            # 3. Exclude sensitive columns
            if any(sk in col_name.lower() for sk in sensitive_keywords):
                continue

            # 4. Exclude identifier columns
            if col.get("is_identifier") is True:
                continue

            l1_columns.append(col)

        # Layer 2: Widget-specific shortlisting
        x_axis_eligible = []
        y_axis_eligible = []

        date_types = {"date", "time", "timestamp", "datetime", "timestamptz", "interval"}
        numeric_types = {"int", "integer", "real", "double", "bigint", "smallint", "float", "decimal", "numeric", "double precision", "tinyint", "mediumint"}
        string_types = {"character varying", "varchar", "text", "char", "varying", "nvarchar", "string"}

        def is_numeric(col_type):
            return any(nt in col_type for nt in numeric_types)

        def is_date(col_type):
            return any(dt in col_type for dt in date_types)

        def is_string(col_type):
            return any(st in col_type for st in string_types)

        for col in l1_columns:
            col_name = col.get("name", "")
            col_type = str(col.get("type", "")).lower()
            is_categorical = col.get("is_categorical", False)

            if widget_type in ("pie", "donut", "pie_chart", "donut_chart", "bar_chart"):
                # X-axis: only is_categorical == True
                if is_categorical:
                    x_axis_eligible.append(col_name)
                # Y-axis: only numeric columns with specific semantic types
                bar_semantics = {
                    "number", "measure", "count", "quantity", "score", "rank", "percentage", "ratio",
                    "currency", "price", "cost", "profit", "loss", "discount", "tax",
                    "duration", "age"
                }
                is_bar_y_eligible = is_numeric(col_type) and col.get("semantic_type") in bar_semantics
                if is_bar_y_eligible:
                    y_axis_eligible.append(col_name)

            elif widget_type in ("histogram", "histogram_chart"):
                histogram_semantics = {
                    "number", "measure", "quantity", "score", "percentage", "ratio",
                    "currency", "price", "cost", "profit", "loss", "discount", "tax",
                    "age", "duration"
                }
                is_hist_eligible = is_numeric(col_type) and col.get("semantic_type") in histogram_semantics
                if is_hist_eligible:
                    x_axis_eligible.append(col_name)
                    y_axis_eligible.append(col_name)

            elif widget_type in ("scatter", "scatter_chart"):
                scatter_semantics = {
                    "number", "measure", "quantity", "score", "percentage", "ratio",
                    "currency", "price", "cost", "profit", "loss", "discount", "tax",
                    "age", "duration"
                }
                is_scatter_eligible = is_numeric(col_type) and col.get("semantic_type") in scatter_semantics
                if is_scatter_eligible:
                    x_axis_eligible.append(col_name)
                    y_axis_eligible.append(col_name)

            elif widget_type in ("line", "line_chart", "multi_line_chart"):
                # Y-axis: only numeric columns with specific semantic types
                line_y_semantics = {
                    "number", "measure", "count", "quantity", "score", "rank", "percentage", "ratio",
                    "currency", "price", "cost", "profit", "loss", "discount", "tax",
                    "duration", "age"
                }
                is_line_y_eligible = is_numeric(col_type) and col.get("semantic_type") in line_y_semantics
                if is_line_y_eligible:
                    y_axis_eligible.append(col_name)

                # X-axis:
                eligible_x = False

                # 1. Date/time/timestamp types
                if is_date(col_type):
                    eligible_x = True

                # 2. Numeric with specific ranges
                elif is_numeric(col_type):
                    try:
                        min_str = col.get("min_value")
                        max_str = col.get("max_value")
                        if min_str is not None and max_str is not None:
                            min_val = int(float(min_str))
                            max_val = int(float(max_str))
                            # Ranges: Month (1-12), Quarter (1-4), Day (1-7), Week (1-53), Year (1900-2100)
                            if (min_val == 1 and max_val == 12) or \
                               (min_val == 1 and max_val == 4) or \
                               (min_val == 1 and max_val == 7) or \
                               (min_val == 1 and (max_val == 52 or max_val == 53)) or \
                               (1900 <= min_val <= 2100 and 1900 <= max_val <= 2100):
                                eligible_x = True
                    except (ValueError, TypeError):
                        pass

                # 3. String containing time keywords and specific distinct counts
                elif is_string(col_type):
                    col_name_lower = col_name.lower()
                    time_keywords = {"year", "month", "week", "day", "quarter", "date"}
                    has_keyword = any(kw in col_name_lower for kw in time_keywords)

                    distinct_count = col.get("distinct_count")
                    if has_keyword and distinct_count is not None:
                        try:
                            dc_val = int(distinct_count)
                            if dc_val in (4, 7, 12, 52, 53):
                                eligible_x = True
                        except (ValueError, TypeError):
                            pass

                if eligible_x:
                    x_axis_eligible.append(col_name)
            elif widget_type == "kpi_card":
                kpi_semantics = {
                    "number", "measure", "count", "quantity", "score", "percentage", "ratio",
                    "currency", "price", "cost", "profit", "loss", "discount", "tax",
                    "duration", "age"
                }
                is_kpi_eligible = is_numeric(col_type) and col.get("semantic_type") in kpi_semantics
                if is_kpi_eligible:
                    y_axis_eligible.append(col_name)
            else:
                # Default: allow all L1 columns
                x_axis_eligible.append(col_name)
                y_axis_eligible.append(col_name)

        return jsonify({
            "success": True,
            "x_axis_eligible": x_axis_eligible,
            "y_axis_eligible": y_axis_eligible
        })

    except Exception as e:
        logger.error(f"[get-eligible-columns] error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500

