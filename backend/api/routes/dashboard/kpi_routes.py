from flask import jsonify, request, g
from auth.routes import require_auth
from utils.logger import logger
from agents.kpi_widget_agent import KPIWidgetAgent
from . import dashboard_blueprint
from .schema_helpers import _get_schema_tables, _collect_column_stats, _qualify_table, _sanitize_ident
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
    db_type     = data.get("db_type", "postgresql")
    schema_name = data.get("schema_name", "public")
    widget_type = data.get("widget_type", "bar_chart")
    table_name  = data.get("table_name", "")
    x_col       = data.get("x_col", "")
    y_col       = data.get("y_col", "")
    agg         = data.get("agg", "SUM").upper()
    icon        = data.get("icon")
    interval    = data.get("interval", 5)

    if not db_id or not table_name:
        return jsonify({"success": False, "message": "db_id and table_name are required"}), 400

    logger.info(
        f"[build-widget] type={widget_type} table={table_name} "
        f"x={x_col} y={y_col} agg={agg} db={db_id}"
    )

    try:
        # 1. Fetch column metadata for context
        tables = _get_schema_tables(org_id, db_id)
        target = next((t for t in tables if t.get("table_name") == table_name), None)
        columns_context = target.get("columns", []) if target else []

        if widget_type == "kpi_card" and db_type in ("postgresql", "mysql"):
            # Bypass LLM and use local query generator
            if db_type == "postgresql":
                from .custom_queries.custom_postgres import kpi_query_generator
            else:
                from .custom_queries.custom_mysql import kpi_query_generator

            sql = kpi_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                column_name=y_col or "*",
                agg=agg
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
        elif widget_type == "bar_chart" and db_type in ("postgresql", "mysql"):
            # Bypass LLM and use local query generator for bar chart
            if db_type == "postgresql":
                from .custom_queries.custom_postgres import bar_chart_query_generator
            else:
                from .custom_queries.custom_mysql import bar_chart_query_generator

            spec = bar_chart_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                x_col=x_col,
                y_col=y_col or "*",
                agg=agg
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
            }
        elif widget_type == "histogram" and db_type in ("postgresql", "mysql"):
            # Bypass LLM and use local query generator for histogram
            if db_type == "postgresql":
                from .custom_queries.custom_postgres import histogram_query_generator
            else:
                from .custom_queries.custom_mysql import histogram_query_generator

            try:
                interval_val = float(interval)
                if interval_val <= 0: interval_val = 5.0
            except (ValueError, TypeError):
                interval_val = 5.0

            spec = histogram_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                col_name=x_col,
                interval=interval_val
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
                "y_label":     "Frequency",
                "label_key":   None,
                "value_key":   None,
                "icon":        None,
                "cleaning_config": {"max_categorical_cardinality": 999999},
            }
        elif widget_type == "line_chart" and db_type in ("postgresql", "mysql"):
            # Bypass LLM and use local query generator for line chart
            if db_type == "postgresql":
                from .custom_queries.custom_postgres import line_chart_query_generator
            else:
                from .custom_queries.custom_mysql import line_chart_query_generator

            spec = line_chart_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                x_col=x_col,
                y_col=y_col or "*",
                agg=agg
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
        elif widget_type == "donut_chart" and db_type in ("postgresql", "mysql"):
            # Bypass LLM and use local query generator for donut chart
            if db_type == "postgresql":
                from .custom_queries.custom_postgres import pie_chart_query_generator
            else:
                from .custom_queries.custom_mysql import pie_chart_query_generator

            spec = pie_chart_query_generator(
                table_name=table_name,
                schema_name=schema_name,
                x_col=x_col,
                y_col=y_col or "*",
                agg=agg
            )
            comp_id = f"custom_{int(time.time() * 1000)}"
            comp = {
                "id":          comp_id,
                "type":        "donut_chart",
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
            # 2. LLM generates full component spec (SQL + axis keys + title)
            spec = kpi_agent.build_from_selections(
                widget_type=widget_type,
                table_name=table_name,
                schema_name=schema_name,
                db_type=db_type,
                x_col=x_col,
                y_col=y_col,
                agg=agg,
                columns_context=columns_context,
            )

            # 3. Build a component dict that _execute_component understands
            comp_id = f"custom_{int(time.time() * 1000)}"
            comp = {
                "id":          comp_id,
                "type":        spec.get("type", widget_type),
                "title":       spec.get("title", f"{table_name} {widget_type}"),
                "size":        "small" if widget_type == "kpi_card" else "medium",
                "_sql":        spec.get("sql", ""),
                "x_key":       spec.get("x_key"),
                "y_key":       spec.get("y_key"),
                "label_key":   spec.get("label_key"),
                "value_key":   spec.get("value_key"),
                "icon":        spec.get("icon"),
            }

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


@dashboard_blueprint.route("/api/dashboard/eligible-columns", methods=["POST"])
@require_auth
def get_eligible_columns():
    """
    POST /api/dashboard/eligible-columns
    Body: { db_id, db_type, schema_name, table_name, widget_type? }
    Returns eligible column lists per visualization role based on cardinality analysis.
    """
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    db_id       = data.get("db_id", "")
    db_type     = data.get("db_type", "postgresql")
    schema_name = data.get("schema_name", "public")
    table_name  = data.get("table_name", "")
    widget_type = data.get("widget_type")

    logger.info(
        f"[eligible-columns] db_id={db_id} table={table_name} "
        f"schema={schema_name} widget_type={widget_type}"
    )

    if not db_id or not table_name:
        return jsonify({"success": False, "message": "db_id and table_name are required"}), 400

    try:
        tables = _get_schema_tables(org_id, db_id)
        target_table = next((t for t in tables if t.get("table_name") == table_name), None)

        if not target_table:
            return jsonify({"success": False, "message": f"Table '{table_name}' not found"}), 404

        columns = target_table.get("columns", [])
        stats   = _collect_column_stats(
            table_name=table_name, schema_name=schema_name,
            db_id=db_id, db_type=db_type, columns=columns,
        )

        total_rows = stats.get("__table__", {}).get("total_rows", 0)
        is_categorical_required = widget_type in ("bar_chart", "line_chart", "donut_chart")

        x_axis_eligible = []
        y_axis_eligible = []
        kpi_value_eligible = []
        table_eligible = []
        donut_eligible = []
        line_x_eligible = []
        line_y_eligible = []
        bar_x_eligible = []
        bar_y_eligible = []
        donut_value_eligible = []
        table_agg_numeric_eligible = []      # numeric cols for agg-mode (MIN/MAX/SUM/AVG/PRODUCT)
        table_agg_categorical_eligible = []  # categorical cols for agg-mode (COUNT/COUNT DISTINCT)

        for col in columns:
            col_name   = col.get("name", "")
            if not col_name:
                continue
            col_type   = (col.get("type") or "").upper()
            name_lower = col_name.lower()
            is_categorical = col.get("is_categorical") is True

            is_id = (
                name_lower in ("id", "uuid", "guid")
                or name_lower.endswith(("_id", "_uuid", "_fk", "_pk", "_key"))
            )
            is_audit = name_lower in (
                "created_at", "updated_at", "created_by", "updated_by",
                "deleted_at", "is_deleted", "deleted",
            )
            is_sensitive = any(kw in name_lower for kw in ("password", "hash", "token", "secret", "session"))

            is_numeric = any(t in col_type for t in (
                "INT", "FLOAT", "DECIMAL", "NUMERIC", "DOUBLE", "REAL", "MONEY",
                "NUMBER", "BIGINT", "SMALLINT", "TINYINT",
            ))
            is_text = any(t in col_type for t in ("VARCHAR", "TEXT", "CHAR", "ENUM", "NVARCHAR", "STRING"))
            is_date = any(t in col_type for t in ("DATE", "TIME", "STAMP"))
            is_boolean = any(t in col_type for t in ("BOOL", "BOOLEAN", "BIT"))

            col_stats   = stats.get(col_name, {})
            cardinality = col_stats.get("cardinality", 0)
            if not cardinality and is_date:
                cardinality = col_stats.get("distinct_months", 0) or 10
            ratio = cardinality / total_rows if total_rows > 0 else 0

            if is_numeric and not is_id and not is_audit:
                kpi_value_eligible.append(col_name)

            if not is_sensitive:
                table_eligible.append(col_name)

            if not is_categorical_required or is_categorical:
                if is_date or (is_numeric and not is_id) or (is_text and not is_id and (cardinality <= 50 or total_rows <= 10)) or is_boolean:
                    line_x_eligible.append(col_name)
                    x_axis_eligible.append(col_name)

            if is_numeric and not is_id and not is_audit:
                line_y_eligible.append(col_name)
                y_axis_eligible.append(col_name)

            if not is_categorical_required or is_categorical:
                if is_date or (is_numeric and not is_id and cardinality <= 50) or (is_text and not is_id and (cardinality <= 50 or total_rows <= 10)) or is_boolean:
                    bar_x_eligible.append(col_name)

            if is_numeric and not is_id and not is_audit:
                bar_y_eligible.append(col_name)

            if not is_categorical_required or is_categorical:
                if (is_text or is_numeric or is_date or is_boolean) and not is_id and not is_audit:
                    if is_boolean or (2 <= cardinality <= 10 and (total_rows <= 10 or ratio <= 0.5)):
                        donut_eligible.append(col_name)

            if is_numeric and not is_id and not is_audit:
                donut_value_eligible.append(col_name)

            # Aggregation-mode eligibility for data_table
            if is_numeric and not is_id and not is_audit:
                table_agg_numeric_eligible.append(col_name)
            if is_categorical or is_boolean:
                table_agg_categorical_eligible.append(col_name)

        # Second pass — add low-cardinality text columns to x/label lists
        for col in columns:
            col_name = col.get("name", "")
            if not col_name:
                continue
            is_categorical = col.get("is_categorical") is True
            if is_categorical_required and not is_categorical:
                continue
            col_type   = (col.get("type") or "").upper()
            name_lower = col_name.lower()
            is_id      = name_lower in ("id", "uuid") or name_lower.endswith(("_id",))
            is_text    = any(t in col_type for t in ("VARCHAR", "TEXT", "CHAR", "STRING"))
            is_boolean = any(t in col_type for t in ("BOOL", "BOOLEAN", "BIT"))
            cardinality = stats.get(col_name, {}).get("cardinality", 0)
            ratio       = cardinality / total_rows if total_rows > 0 else 0
            if is_boolean or (is_text and not is_id and cardinality <= 30 and ratio <= 0.8):
                for lst in (line_x_eligible, bar_x_eligible, x_axis_eligible):
                    if col_name not in lst:
                        lst.append(col_name)
                if is_boolean or (2 <= cardinality <= 10 and (total_rows <= 10 or ratio <= 0.5)):
                    if col_name not in donut_eligible:
                        donut_eligible.append(col_name)

        return jsonify({
            "success":                      True,
            "x_axis_eligible":              x_axis_eligible,
            "y_axis_eligible":              y_axis_eligible,
            "kpi_value_eligible":           kpi_value_eligible,
            "table_eligible":               table_eligible,
            "donut_eligible":               donut_eligible,
            "line_x_eligible":              line_x_eligible,
            "line_y_eligible":              line_y_eligible,
            "bar_x_eligible":               bar_x_eligible,
            "bar_y_eligible":               bar_y_eligible,
            "donut_value_eligible":         donut_value_eligible,
            "table_agg_numeric_eligible":   table_agg_numeric_eligible,
            "table_agg_categorical_eligible": table_agg_categorical_eligible,
        }), 200

    except Exception as e:
        logger.error(f"[eligible-columns] error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


def _quote_ident(name: str, db_type: str) -> str:
    sanitized = _sanitize_ident(name)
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
            agg_mode?, agg_col?, agg_func? }
    """
    data = request.get_json() or {}
    org_id = getattr(g, "org_id", None) or data.get("org_id", "default")
    db_id = data.get("db_id", "")
    db_type = data.get("db_type", "postgresql")
    schema_name = data.get("schema_name", "public")
    table_name = data.get("table_name", "")
    columns = data.get("columns", [])
    conditions = data.get("conditions", [])
    agg_mode = bool(data.get("agg_mode", False))
    agg_col = data.get("agg_col", "")
    agg_func = data.get("agg_func", "COUNT")
    agg_col_is_categorical = bool(data.get("agg_col_is_categorical", False))

    if not db_id or not table_name:
        return jsonify({"success": False, "message": "db_id and table_name are required"}), 400

    logger.info(
        f"[build-custom-table] table={table_name} "
        f"columns={columns} conditions={conditions} "
        f"agg_mode={agg_mode} agg_col={agg_col} agg_func={agg_func} db={db_id}"
    )

    try:
        if agg_mode:
            # ── Aggregation mode: single agg_func(agg_col) ────────────────────
            if db_type == "postgresql":
                from .custom_queries.custom_postgres import table_agg_query_generator
                sql = table_agg_query_generator(
                    table_name=table_name,
                    schema_name=schema_name,
                    agg_col=agg_col,
                    agg_func=agg_func,
                    is_categorical=agg_col_is_categorical,
                )
            else:
                from .custom_queries.custom_mysql import table_agg_query_generator as mysql_table_agg
                sql = mysql_table_agg(
                    table_name=table_name,
                    schema_name=schema_name,
                    agg_col=agg_col,
                    agg_func=agg_func,
                    is_categorical=agg_col_is_categorical,
                )
            title = f"{agg_func}({agg_col or '*'}) — {table_name}"
        else:
            # ── Normal column-select mode ──────────────────────────────────────
            if db_type == "postgresql":
                from .custom_queries.custom_postgres import table_query_generator
                sql = table_query_generator(
                    table_name=table_name,
                    schema_name=schema_name,
                    columns=columns,
                    conditions=conditions
                )
            else:
                table_ref = _qualify_table(table_name, schema_name, db_type)

                if not columns or columns == ["*"] or (len(columns) == 1 and columns[0] == "*"):
                    columns_str = "*"
                else:
                    columns_str = ", ".join(_quote_ident(c, db_type) for c in columns)

                sql = f"SELECT {columns_str} FROM {table_ref}"

                snippets = []
                for cond in conditions:
                    snippet = _build_condition_sql(cond, db_type)
                    if snippet:
                        snippets.append(snippet)

                if snippets:
                    sql += " WHERE " + " AND ".join(snippets)

                sql += " LIMIT 100"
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

