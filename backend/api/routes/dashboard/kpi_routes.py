from flask import jsonify, request, g
from auth.routes import require_auth
from utils.logger import logger
from agents.kpi_widget_agent import KPIWidgetAgent
from . import dashboard_blueprint
from .schema_helpers import _get_schema_tables, _collect_column_stats
from .executor import _execute_component
import time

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

    if not db_id or not table_name:
        return jsonify({"success": False, "message": "db_id and table_name are required"}), 400

    logger.info(
        f"[build-widget] type={widget_type} table={table_name} "
        f"x={x_col} y={y_col} agg={agg} db={db_id}"
    )

    try:
        # 1. Fetch column metadata for LLM context
        tables = _get_schema_tables(org_id, db_id)
        target = next((t for t in tables if t.get("table_name") == table_name), None)
        columns_context = target.get("columns", []) if target else []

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
        }

        if not comp["_sql"]:
            return jsonify({"success": False, "message": "LLM did not return a SQL query"}), 500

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
        # Fetch schema context from vector store
        tables = _get_schema_tables(org_id, db_id)
        
        # Format table schema context to be lighter for LLM
        schema_context = []
        for t in tables:
            schema_context.append({
                "table_name": t.get("table_name"),
                "description": t.get("table_details", {}).get("description") if isinstance(t.get("table_details"), dict) else "",
                "columns": [
                    {
                        "name": col.get("name"),
                        "type": col.get("type"),
                        "description": col.get("description")
                    } for col in t.get("columns", [])
                ]
            })

        # Run the AI agent
        widget_config = kpi_agent.run(prompt, db_type, schema_name, schema_context)
        
        return jsonify({
            "success": True,
            "widget": widget_config
        }), 200

    except Exception as e:
        logger.error(f"generate_ai_widget error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


@dashboard_blueprint.route("/api/dashboard/eligible-columns", methods=["POST"])
@require_auth
def get_eligible_columns():
    """
    POST /api/dashboard/eligible-columns
    Body: { db_id, db_type, schema_name, table_name }
    Returns JSON with lists of eligible columns for each type of visualization.
    """
    data = request.get_json() or {}
    org_id = getattr(g, "org_id", None) or data.get("org_id", "default")
    db_id = data.get("db_id", "")
    db_type = data.get("db_type", "postgresql")
    schema_name = data.get("schema_name", "public")
    table_name = data.get("table_name", "")

    logger.info(f"get_eligible_columns endpoint hit | db_id={db_id} | table_name={table_name} | schema={schema_name}")

    if not db_id or not table_name:
        return jsonify({"success": False, "message": "db_id and table_name are required"}), 400

    try:
        tables = _get_schema_tables(org_id, db_id)
        target_table = None
        for t in tables:
            if t.get("table_name") == table_name:
                target_table = t
                break

        if not target_table:
            return jsonify({"success": False, "message": f"Table '{table_name}' not found in index"}), 404

        columns = target_table.get("columns", [])
        
        # Collect stats for cardinality analysis
        stats = _collect_column_stats(
            table_name=table_name,
            schema_name=schema_name,
            db_id=db_id,
            db_type=db_type,
            columns=columns
        )

        total_rows = stats.get("__table__", {}).get("total_rows", 0)

        x_axis_eligible = []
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

        for col in columns:
            col_name = col.get("name", "")
            if not col_name:
                continue
            col_type = (col.get("type") or "").upper()
            name_lower = col_name.lower()

            # Rule 1: Regex checks for ID, audit, and sensitive attributes
            is_id = (
                name_lower == "id" 
                or name_lower == "uuid" 
                or name_lower == "guid" 
                or name_lower.endswith("_id") 
                or name_lower.endswith("_uuid") 
                or name_lower.endswith("_fk") 
                or name_lower.endswith("_pk") 
                or name_lower.endswith("_key")
            )
            is_audit = name_lower in (
                "created_at", "updated_at", "created_by", "updated_by", 
                "deleted_at", "is_deleted", "deleted"
            )
            is_sensitive = (
                "password" in name_lower 
                or "hash" in name_lower 
                or "token" in name_lower 
                or "secret" in name_lower 
                or "session" in name_lower
            )

            is_numeric = any(t in col_type for t in (
                "INT", "FLOAT", "DECIMAL", "NUMERIC", "DOUBLE", "REAL", "MONEY",
                "NUMBER", "BIGINT", "SMALLINT", "TINYINT"
            ))
            is_text = any(t in col_type for t in (
                "VARCHAR", "TEXT", "CHAR", "ENUM", "NVARCHAR", "STRING"
            ))
            is_date = any(t in col_type for t in ("DATE", "TIME", "STAMP"))

            col_stats = stats.get(col_name, {})
            cardinality = col_stats.get("cardinality", 0)
            
            if not cardinality and is_date:
                cardinality = col_stats.get("distinct_months", 0) or 10

            ratio = cardinality / total_rows if total_rows > 0 else 0

            # Rule 2 & 3: Segment by visual roles
            # KPI value column (requires numeric metrics, not ids or audit dates)
            if is_numeric and not is_id and not is_audit:
                kpi_value_eligible.append(col_name)

            # Table display (excludes password hashes, tokens, secrets)
            if not is_sensitive:
                table_eligible.append(col_name)

            # Line Chart Label (X-Axis: prefers dates/numbers, text only if small set)
            if is_date or (is_numeric and not is_id) or (is_text and not is_id and (cardinality <= 50 or total_rows <= 10)):
                line_x_eligible.append(col_name)
                x_axis_eligible.append(col_name)

            # Line Chart Metric (Y-Axis: numeric)
            if is_numeric and not is_id and not is_audit:
                line_y_eligible.append(col_name)
                y_axis_eligible.append(col_name)

            # Bar Chart Label (X-Axis: categoricals, dates, discrete numbers)
            if is_date or (is_numeric and not is_id and cardinality <= 50) or (is_text and not is_id and (cardinality <= 50 or total_rows <= 10)):
                bar_x_eligible.append(col_name)
            
            # Bar Chart Metric (Y-Axis: numeric)
            if is_numeric and not is_id and not is_audit:
                bar_y_eligible.append(col_name)

            # Pie/Donut Chart Label: Slices must be distinct groups of size 2-10
            # Slices with too many slices (>10) or high unique ratio make pie charts unreadable
            if (is_text or is_numeric or is_date) and not is_id and not is_audit:
                if 2 <= cardinality <= 10:
                    if total_rows <= 10 or ratio <= 0.5:
                        donut_eligible.append(col_name)

            # Pie/Donut Chart Metric: numeric
            if is_numeric and not is_id and not is_audit:
                donut_value_eligible.append(col_name)

        # Merge additional checks for x_axis / labels
        for col in columns:
            col_name = col.get("name", "")
            if not col_name:
                continue
            col_type = (col.get("type") or "").upper()
            name_lower = col_name.lower()
            is_id = (
                name_lower == "id" 
                or name_lower.endswith("_id")
            )
            is_text = any(t in col_type for t in ("VARCHAR", "TEXT", "CHAR", "STRING"))
            col_stats = stats.get(col_name, {})
            cardinality = col_stats.get("cardinality", 0)
            ratio = cardinality / total_rows if total_rows > 0 else 0
            
            if is_text and not is_id and (cardinality <= 30 and ratio <= 0.8):
                if col_name not in line_x_eligible:
                    line_x_eligible.append(col_name)
                if col_name not in bar_x_eligible:
                    bar_x_eligible.append(col_name)
                if col_name not in x_axis_eligible:
                    x_axis_eligible.append(col_name)

        logger.info(
            f"get_eligible_columns success: "
            f"line_x={line_x_eligible}, line_y={line_y_eligible}, "
            f"bar_x={bar_x_eligible}, bar_y={bar_y_eligible}, "
            f"donut_label={donut_eligible}, donut_val={donut_value_eligible}"
        )

        return jsonify({
            "success": True,
            "x_axis_eligible": x_axis_eligible,
            "y_axis_eligible": y_axis_eligible,
            "kpi_value_eligible": kpi_value_eligible,
            "table_eligible": table_eligible,
            "donut_eligible": donut_eligible,
            "line_x_eligible": line_x_eligible,
            "line_y_eligible": line_y_eligible,
            "bar_x_eligible": bar_x_eligible,
            "bar_y_eligible": bar_y_eligible,
            "donut_value_eligible": donut_value_eligible
        }), 200

    except Exception as e:
        logger.error(f"get_eligible_columns error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500

