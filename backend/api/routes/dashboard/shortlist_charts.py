from flask import jsonify, request, g
from auth.routes import require_auth
from utils.logger import logger
from . import dashboard_blueprint
from .schema_helpers import _get_schema_tables
from collections import deque


def find_fk_link(tables, t1_name, t2_name):
    """Return a single FK link dict between two tables, or None."""
    t1 = next((t for t in tables if t["table_name"] == t1_name), None)
    if t1:
        for col in t1.get("columns", []):
            if col.get("foreign_key_table") == t2_name:
                return {
                    "table1": t1_name,
                    "table2": t2_name,
                    "col1": col["name"],
                    "col2": col.get("foreign_key_column") or col["name"]
                }
    t2 = next((t for t in tables if t["table_name"] == t2_name), None)
    if t2:
        for col in t2.get("columns", []):
            if col.get("foreign_key_table") == t1_name:
                return {
                    "table1": t2_name,
                    "table2": t1_name,
                    "col1": col["name"],
                    "col2": col.get("foreign_key_column") or col["name"]
                }
    return None


def find_join_chain(tables, table_names: list):
    """
    BFS spanning tree to find a connected chain of FK joins
    that connects all tables in `table_names`.

    Returns a list of join dicts (each has table1, table2, col1, col2)
    that form a spanning tree, or None if the tables cannot all be
    connected through foreign keys.
    """
    unique_tables = list(dict.fromkeys(table_names))   # preserve order, deduplicate
    if len(unique_tables) <= 1:
        return []   # same table or single table — no joins needed

    # Build adjacency: for every pair of unique tables, check FK
    adj = {t: [] for t in unique_tables}
    fk_cache = {}
    for i, ta in enumerate(unique_tables):
        for tb in unique_tables[i + 1:]:
            link = find_fk_link(tables, ta, tb)
            if link:
                adj[ta].append(tb)
                adj[tb].append(ta)
                fk_cache[(ta, tb)] = link
                fk_cache[(tb, ta)] = link

    # BFS to find a spanning tree rooted at unique_tables[0]
    visited = {unique_tables[0]}
    queue = deque([unique_tables[0]])
    joins = []

    while queue:
        node = queue.popleft()
        for neighbour in adj[node]:
            if neighbour not in visited:
                visited.add(neighbour)
                queue.append(neighbour)
                link = fk_cache.get((node, neighbour)) or fk_cache.get((neighbour, node))
                joins.append(link)

    # If we couldn't reach all tables the graph is disconnected
    if len(visited) < len(unique_tables):
        unreachable = [t for t in unique_tables if t not in visited]
        return None, unreachable

    return joins, []


@dashboard_blueprint.route("/api/dashboard/shortlist-charts", methods=["POST"])
@require_auth
def shortlist_charts():
    """
    POST /api/dashboard/shortlist-charts
    Body: { db_id, db_type, schema_name, selected_columns }
    """
    data = request.get_json() or {}
    org_id = getattr(g, "org_id", None) or data.get("org_id", "default")
    db_id = data.get("db_id", "")
    selected_columns = data.get("selected_columns", [])

    if not db_id:
        return jsonify({"success": False, "message": "db_id is required"}), 400

    try:
        tables = _get_schema_tables(org_id, db_id)

        # 1. Parse qualified columns and retrieve their metadata
        selected_metas = []
        for item in selected_columns:
            col_str = item.get("column", "") if isinstance(item, dict) else item
            if not isinstance(col_str, str) or "." not in col_str:
                continue
            t_name, c_name = col_str.split(".", 1)
            target_table = next((t for t in tables if t.get("table_name") == t_name), None)
            if not target_table:
                continue
            col = next((c for c in target_table.get("columns", []) if c.get("name") == c_name), None)
            if not col:
                continue

            col_meta = col.copy()
            col_meta["name"] = col_str
            col_meta["table_name"] = t_name
            selected_metas.append(col_meta)

        # 2. Type helper definitions
        date_types = {"date", "time", "timestamp", "datetime", "timestamptz", "interval"}
        numeric_types = {"int", "integer", "real", "double", "bigint", "smallint", "float", "decimal", "numeric", "double precision", "tinyint", "mediumint"}
        string_types = {"character varying", "varchar", "text", "char", "varying", "nvarchar", "string"}

        def is_numeric(col_type):
            return any(nt in str(col_type).lower() for nt in numeric_types)

        def is_date(col_type):
            return any(dt in str(col_type).lower() for dt in date_types)

        def is_string(col_type):
            return any(st in str(col_type).lower() for st in string_types)

        # 3. Widget-specific semantic type sets
        kpi_semantics = {
            "number", "measure", "count", "quantity", "score", "percentage", "ratio",
            "currency", "price", "cost", "profit", "loss", "discount", "tax",
            "duration", "age"
        }
        scatter_histogram_semantics = {
            "number", "measure", "quantity", "score", "percentage", "ratio",
            "currency", "price", "cost", "profit", "loss", "discount", "tax",
            "age", "duration"
        }
        bar_semantics = {
            "number", "measure", "count", "quantity", "score", "rank", "percentage", "ratio",
            "currency", "price", "cost", "profit", "loss", "discount", "tax",
            "duration", "age"
        }
        line_y_semantics = {
            "number", "measure", "count", "quantity", "score", "rank", "percentage", "ratio",
            "currency", "price", "cost", "profit", "loss", "discount", "tax",
            "duration", "age"
        }

        # 4. Classify columns
        classified = []
        for col in selected_metas:
            col_name = col.get("name", "")
            col_type = str(col.get("type", "")).lower()
            is_categorical = col.get("is_categorical", False)

            # Check if eligible as line chart X-axis
            is_line_x = False
            if is_date(col_type):
                is_line_x = True
            elif is_numeric(col_type):
                try:
                    min_str = col.get("min_value")
                    max_str = col.get("max_value")
                    if min_str is not None and max_str is not None:
                        min_val = int(float(min_str))
                        max_val = int(float(max_str))
                        if (min_val == 1 and max_val == 12) or \
                           (min_val == 1 and max_val == 4) or \
                           (min_val == 1 and max_val == 7) or \
                           (min_val == 1 and (max_val == 52 or max_val == 53)) or \
                           (1900 <= min_val <= 2100 and 1900 <= max_val <= 2100):
                            is_line_x = True
                except (ValueError, TypeError):
                    pass
            elif is_string(col_type):
                col_name_lower = col_name.lower()
                time_keywords = {"year", "month", "week", "day", "quarter", "date"}
                has_keyword = any(kw in col_name_lower for kw in time_keywords)
                distinct_count = col.get("distinct_count")
                if has_keyword and distinct_count is not None:
                    try:
                        dc_val = int(distinct_count)
                        if dc_val in (4, 7, 12, 52, 53):
                            is_line_x = True
                    except (ValueError, TypeError):
                        pass

            classified.append({
                "table_name": col["table_name"],
                "name": col_name,
                "is_kpi_val": is_numeric(col_type) and col.get("semantic_type") in kpi_semantics,
                "is_hist_x": is_numeric(col_type) and col.get("semantic_type") in scatter_histogram_semantics,
                "is_scatter_x_y": is_numeric(col_type) and col.get("semantic_type") in scatter_histogram_semantics,
                "is_bar_x": is_categorical,
                "is_bar_y": is_numeric(col_type) and col.get("semantic_type") in bar_semantics,
                "is_line_x": is_line_x,
                "is_line_y": is_numeric(col_type) and col.get("semantic_type") in line_y_semantics
            })

        # 5. Generate candidates
        charts = []
        join_info = None   # kept for backward-compat with 2-table widgets

        # ── Multi-table join resolution (N tables) ──────────────────────────
        all_table_names = [c["table_name"] for c in classified]
        unique_tables = list(dict.fromkeys(all_table_names))

        if len(unique_tables) > 1:
            join_chain, unreachable = find_join_chain(tables, unique_tables)
            if join_chain is None:
                reason = (
                    f"Some tables could not be connected via foreign keys: "
                    f"{', '.join(unreachable)}. "
                    f"Please select columns from tables that share a foreign key relationship."
                )
                return jsonify({"success": True, "charts": [], "reason": reason}), 200
            # join_chain is a list of FK dicts; pass it along in chart specs
            # For backward-compat single-join case, set join_info to the first link
            join_info = join_chain[0] if len(join_chain) == 1 else join_chain

        # Always allow data table for any selected columns
        if len(classified) > 0:
            names_str = ", ".join([c["name"].split(".", 1)[1].replace('_', ' ').title() for c in classified])
            charts.append({
                "widget_type": "data_table",
                "title": f"Data Table of {names_str}",
                "join_info": join_info
            })

        # Single column charts: KPI Card and Histogram
        for col in classified:
            c_label = col["name"].split(".", 1)[1].replace('_', ' ').title()
            if col["is_kpi_val"]:
                charts.append({
                    "widget_type": "kpi_card",
                    "val_col": col["name"],
                    "title": f"Count of {c_label}"
                })
            if col["is_hist_x"]:
                charts.append({
                    "widget_type": "histogram",
                    "x_col": col["name"],
                    "title": f"Distribution of {c_label}"
                })

        # Pairwise charts: Bar, Pie, Donut, Line, Scatter
        # Iterate all ordered pairs so 3+ columns get as many chart candidates as possible
        seen_pairs = set()
        for i, c1 in enumerate(classified):
            for j, c2 in enumerate(classified):
                if i == j:
                    continue
                pair_key = (c1["name"], c2["name"])
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)

                # Bar / Pie / Donut
                if c1["is_bar_x"] and c2["is_bar_y"]:
                    title_name = c2["name"].split(".", 1)[1].replace('_', ' ').title()
                    x_name = c1["name"].split(".", 1)[1].replace('_', ' ').title()
                    charts.append({
                        "widget_type": "bar_chart",
                        "x_col": c1["name"],
                        "y_col": c2["name"],
                        "title": f"Count of {title_name} by {x_name}",
                        "join_info": join_info
                    })
                    charts.append({
                        "widget_type": "pie_chart",
                        "x_col": c1["name"],
                        "y_col": c2["name"],
                        "title": f"Count of {title_name} Distribution by {x_name}",
                        "join_info": join_info
                    })
                    charts.append({
                        "widget_type": "donut_chart",
                        "x_col": c1["name"],
                        "y_col": c2["name"],
                        "title": f"Count of {title_name} Breakdown by {x_name}",
                        "join_info": join_info
                    })

                # Line Chart
                if c1["is_line_x"] and c2["is_line_y"]:
                    title_name = c2["name"].split(".", 1)[1].replace('_', ' ').title()
                    x_name = c1["name"].split(".", 1)[1].replace('_', ' ').title()
                    charts.append({
                        "widget_type": "line_chart",
                        "x_col": c1["name"],
                        "y_col": c2["name"],
                        "title": f"Count of {title_name} Trend over {x_name}",
                        "join_info": join_info
                    })

                # Scatter
                if c1["is_scatter_x_y"] and c2["is_scatter_x_y"]:
                    rev_key = (c2["name"], c1["name"])
                    if rev_key not in seen_pairs:   # avoid A-vs-B and B-vs-A duplicates
                        y_name = c2["name"].split(".", 1)[1].replace('_', ' ').title()
                        x_name = c1["name"].split(".", 1)[1].replace('_', ' ').title()
                        charts.append({
                            "widget_type": "scatter_chart",
                            "x_col": c1["name"],
                            "y_col": c2["name"],
                            "title": f"{y_name} vs {x_name}",
                            "join_info": join_info
                        })

        return jsonify({"success": True, "charts": charts}), 200

    except Exception as e:
        logger.error(f"[shortlist-charts] error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500
