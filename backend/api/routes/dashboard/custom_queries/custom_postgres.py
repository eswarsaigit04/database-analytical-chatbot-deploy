def kpi_query_generator(table_name: str, schema_name: str, column_name: str, agg: str) -> str:
    """
    Generates a PostgreSQL query for KPI widgets.
    Uses proper double-quoting for schema, table, and column identifiers.
    """
    def q(ident: str) -> str:
        if not ident or ident == "*":
            return "*"
        # Escape double quotes by doubling them
        escaped = ident.replace('"', '""')
        return f'"{escaped}"'

    quoted_schema = q(schema_name)
    quoted_table = q(table_name)
    quoted_col = q(column_name)

    valid_aggs = {"COUNT", "SUM", "AVG", "MIN", "MAX"}
    agg_func = agg.upper() if agg else "COUNT"
    if agg_func not in valid_aggs:
        agg_func = "COUNT"

    # Construct qualified table reference
    if quoted_schema and quoted_schema != "*":
        table_ref = f"{quoted_schema}.{quoted_table}"
    else:
        table_ref = quoted_table

    # Construct and return query
    return f"SELECT {agg_func}({quoted_col}) AS value FROM {table_ref}"


def bar_chart_query_generator(table_name: str, schema_name: str, x_col: str, y_col: str, agg: str) -> dict:
    """
    Generates a PostgreSQL query and keys for Bar Chart widgets.
    Uses proper double-quoting and alias mapping.
    """
    def q(ident: str) -> str:
        if not ident or ident == "*":
            return "*"
        escaped = ident.replace('"', '""')
        return f'"{escaped}"'

    quoted_schema = q(schema_name)
    quoted_table = q(table_name)
    quoted_x = q(x_col)
    quoted_y = q(y_col)

    x_alias = x_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_") if x_col else "label"
    y_col_clean = y_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_") if (y_col and y_col != "*") else ""
    
    agg_upper = agg.upper() if agg else "SUM"

    if agg_upper == "NONE":
        y_alias = y_col_clean if y_col_clean else "value"
    elif agg_upper == "COUNT":
        y_alias = "count"
    elif not y_col_clean:
        y_alias = agg_upper.lower()
    else:
        y_alias = f"{y_col_clean}_{agg_upper.lower()}"

    if quoted_schema and quoted_schema != "*":
        table_ref = f"{quoted_schema}.{quoted_table}"
    else:
        table_ref = quoted_table

    if agg_upper == "NONE":
        sql = f"SELECT {quoted_x} AS {q(x_alias)}, {quoted_y} AS {q(y_alias)} FROM {table_ref} ORDER BY {quoted_x} ASC LIMIT 200"
    else:
        if agg_upper == "COUNT":
            agg_expr = "COUNT(*)"
        else:
            agg_expr = f"{agg_upper}({quoted_y})" if y_col != "*" else f"{agg_upper}(*)"
        sql = f"SELECT {quoted_x} AS {q(x_alias)}, {agg_expr} AS {q(y_alias)} FROM {table_ref} GROUP BY {quoted_x} ORDER BY {quoted_x} ASC LIMIT 200"

    title_y = y_col if (y_col and y_col != "*") else "Items"
    title = f"{agg_upper.capitalize()} of {title_y} by {x_col}" if agg_upper != "NONE" else f"{title_y} by {x_col}"

    return {
        "sql": sql,
        "x_key": x_alias,
        "y_key": y_alias,
        "title": title,
    }


def line_chart_query_generator(table_name: str, schema_name: str, x_col: str, y_col: str, agg: str) -> dict:
    """
    Generates a PostgreSQL query and keys for Line Chart widgets.
    Uses proper double-quoting and alias mapping.
    """
    return bar_chart_query_generator(table_name, schema_name, x_col, y_col, agg)


def pie_chart_query_generator(table_name: str, schema_name: str, x_col: str, y_col: str, agg: str) -> dict:
    """
    Generates a PostgreSQL query and keys for Pie/Donut Chart widgets.
    Uses proper double-quoting, label/value alias mapping, and orders by value descending with a limit of 50.
    """
    def q(ident: str) -> str:
        if not ident or ident == "*":
            return "*"
        escaped = ident.replace('"', '""')
        return f'"{escaped}"'

    quoted_schema = q(schema_name)
    quoted_table = q(table_name)
    quoted_x = q(x_col)
    quoted_y = q(y_col)

    x_alias = x_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_") if x_col else "label"
    y_col_clean = y_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_") if (y_col and y_col != "*") else ""
    
    agg_upper = agg.upper() if agg else "SUM"

    if agg_upper == "NONE":
        y_alias = y_col_clean if y_col_clean else "value"
    elif agg_upper == "COUNT":
        y_alias = "count"
    elif not y_col_clean:
        y_alias = agg_upper.lower()
    else:
        y_alias = f"{y_col_clean}_{agg_upper.lower()}"

    if quoted_schema and quoted_schema != "*":
        table_ref = f"{quoted_schema}.{quoted_table}"
    else:
        table_ref = quoted_table

    if agg_upper == "NONE":
        sql = f"SELECT {quoted_x} AS {q(x_alias)}, {quoted_y} AS {q(y_alias)} FROM {table_ref} ORDER BY {q(y_alias)} DESC LIMIT 50"
    else:
        if agg_upper == "COUNT":
            agg_expr = "COUNT(*)"
        else:
            agg_expr = f"{agg_upper}({quoted_y})" if y_col != "*" else f"{agg_upper}(*)"
        sql = f"SELECT {quoted_x} AS {q(x_alias)}, {agg_expr} AS {q(y_alias)} FROM {table_ref} GROUP BY {quoted_x} ORDER BY {q(y_alias)} DESC LIMIT 50"

    title_y = y_col if (y_col and y_col != "*") else "Items"
    title = f"{agg_upper.capitalize()} of {title_y} by {x_col}" if agg_upper != "NONE" else f"{title_y} by {x_col}"

    return {
        "sql": sql,
        "label_key": x_alias,
        "value_key": y_alias,
        "title": title,
    }


def table_query_generator(table_name: str, schema_name: str, columns: list, conditions: list) -> str:
    """
    Generates a PostgreSQL query for custom Data Tables.
    Uses proper double-quoting and processes condition where clauses.
    """
    def q(ident: str) -> str:
        if not ident or ident == "*":
            return "*"
        escaped = ident.replace('"', '""')
        return f'"{escaped}"'

    quoted_schema = q(schema_name)
    quoted_table = q(table_name)

    if not columns or columns == ["*"] or (len(columns) == 1 and columns[0] == "*"):
        columns_str = "*"
    else:
        columns_str = ", ".join(q(c) for c in columns)

    if quoted_schema and quoted_schema != "*":
        table_ref = f"{quoted_schema}.{quoted_table}"
    else:
        table_ref = quoted_table

    sql = f"SELECT {columns_str} FROM {table_ref}"

    def build_condition_sql(cond: dict) -> str:
        col_name = cond.get("columnName")
        if not col_name:
            return ""
        q_col = q(col_name)
        
        is_range = bool(cond.get("isRange", False))
        col_type = cond.get("type", "text")
        
        def escape_val(v):
            if v is None:
                return ""
            v_str = str(v).replace("'", "''")
            import re
            if bool(re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", v_str)):
                v_str = v_str.replace("T", " ")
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

    snippets = []
    for cond in conditions:
        snippet = build_condition_sql(cond)
        if snippet:
            snippets.append(snippet)
            
    if snippets:
        sql += " WHERE " + " AND ".join(snippets)
        
    sql += " LIMIT 100"
    return sql


def table_agg_query_generator(
    table_name: str,
    schema_name: str,
    agg_col: str,
    agg_func: str,
    is_categorical: bool = False,
) -> str:
    """
    Generates a PostgreSQL aggregation query for Data Table aggregation mode.

    Categorical column behaviour (is_categorical=True):
      COUNT          -> SELECT col, COUNT(*) AS count FROM table GROUP BY col ORDER BY count DESC
      COUNT DISTINCT -> SELECT COUNT(DISTINCT col) AS count_distinct FROM table  (scalar)
      MODE           -> SELECT col AS mode FROM table GROUP BY col ORDER BY COUNT(*) DESC LIMIT 1

    Numeric column behaviour (is_categorical=False):
      COUNT, SUM, AVG, MIN, MAX, PRODUCT, COUNT DISTINCT -> scalar aggregate
    """
    def q(ident: str) -> str:
        if not ident or ident == "*":
            return "*"
        escaped = ident.replace('"', '""')
        return f'"{escaped}"'

    quoted_schema = q(schema_name)
    quoted_table = q(table_name)
    quoted_col = q(agg_col) if agg_col else "*"

    if quoted_schema and quoted_schema != "*":
        table_ref = f"{quoted_schema}.{quoted_table}"
    else:
        table_ref = quoted_table

    agg_upper = (agg_func or "COUNT").upper().strip()

    # ── Categorical column logic ──────────────────────────────────────────────
    if is_categorical and agg_col:
        if agg_upper == "COUNT":
            # GROUP BY query: one row per category with its row count
            count_alias = q("count")
            return (
                f'SELECT {quoted_col}, COUNT(*) AS {count_alias} '
                f'FROM {table_ref} '
                f'GROUP BY {quoted_col} '
                f'ORDER BY {count_alias} DESC'
            )
        elif agg_upper == "COUNT DISTINCT":
            # Scalar: how many unique category values exist
            col_clean = agg_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_")
            return f'SELECT COUNT(DISTINCT {quoted_col}) AS "{col_clean}_count_distinct" FROM {table_ref}'
        elif agg_upper == "MODE":
            count_alias = q("count")
            return (
                f'SELECT {quoted_col}, COUNT(*) AS {count_alias} '
                f'FROM {table_ref} '
                f'GROUP BY {quoted_col} '
                f'ORDER BY {count_alias} DESC '
                f'LIMIT 1'
            )
        else:
            # Fallback: treat as COUNT
            count_alias = q("count")
            return (
                f'SELECT {quoted_col}, COUNT(*) AS {count_alias} '
                f'FROM {table_ref} '
                f'GROUP BY {quoted_col} '
                f'ORDER BY {count_alias} DESC'
            )

    # ── Numeric / scalar logic ────────────────────────────────────────────────
    if agg_upper == "COUNT DISTINCT":
        col_expr = f"COUNT(DISTINCT {quoted_col})" if agg_col else "COUNT(*)"
        alias = "count_distinct"
    elif agg_upper == "COUNT":
        col_expr = f"COUNT({quoted_col})" if agg_col else "COUNT(*)"
        alias = "count"
    elif agg_upper == "SUM":
        col_expr = f"SUM({quoted_col})"
        alias = "sum"
    elif agg_upper == "AVG":
        col_expr = f"AVG({quoted_col})"
        alias = "avg"
    elif agg_upper == "MIN":
        col_expr = f"MIN({quoted_col})"
        alias = "min"
    elif agg_upper == "MAX":
        col_expr = f"MAX({quoted_col})"
        alias = "max"
    elif agg_upper == "PRODUCT":
        # PostgreSQL: EXP(SUM(LN(ABS(col)))) — approximate product via logarithm
        col_expr = f"EXP(SUM(LN(ABS({quoted_col}))))"
        alias = "product"
    elif agg_upper == "MODE":
        # Mode for numeric: most frequently occurring value
        col_expr = f"MODE() WITHIN GROUP (ORDER BY {quoted_col})"
        alias = "mode"
    else:
        col_expr = "COUNT(*)"
        alias = "count"

    col_clean = agg_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_") if agg_col else ""
    result_alias = f"{col_clean}_{alias}" if col_clean else alias

    return f'SELECT {col_expr} AS "{result_alias}" FROM {table_ref}'

def histogram_query_generator(
    table_name: str, schema_name: str, col_name: str, interval: float,
    y_col: str = None, agg: str = "COUNT",
) -> dict:
    """
    Generates a PostgreSQL query and keys for Histogram widgets.
    Bins x_col into string ranges (e.g. '0-999') based on interval.
    Optional y_col: if provided, aggregates that column per bin (SUM/AVG/MIN/MAX).
    When y_col is absent or '*', defaults to COUNT(*).
    """
    def q(ident: str) -> str:
        if not ident or ident == "*":
            return "*"
        escaped = ident.replace('"', '""')
        return f'"{escaped}"'

    quoted_schema = q(schema_name)
    quoted_table  = q(table_name)
    quoted_col    = q(col_name)
    interval_val  = float(interval)

    table_ref = f"{quoted_schema}.{quoted_table}" if (quoted_schema and quoted_schema != "*") else quoted_table
    bin_alias = "bin_range"

    # Determine Y aggregation
    use_y = y_col and y_col != "*"
    agg_upper = (agg or "COUNT").upper()
    if use_y:
        quoted_y = q(y_col)
        y_col_clean = y_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_")
        if agg_upper == "COUNT":
            agg_expr = "COUNT(*)"
            y_alias  = "count"
        else:
            agg_expr = f"{agg_upper}({quoted_y})"
            y_alias  = f"{y_col_clean}_{agg_upper.lower()}"
    else:
        agg_expr = "COUNT(*)"
        y_alias  = "count"

    sql = (
        f"SELECT "
        f"CONCAT(CAST(FLOOR({quoted_col} / {interval_val}) * {interval_val} AS VARCHAR), "
        f"'-', "
        f"CAST(FLOOR({quoted_col} / {interval_val}) * {interval_val} + {interval_val} - 1 AS VARCHAR)) AS {q(bin_alias)}, "
        f"{agg_expr} AS {q(y_alias)} "
        f"FROM {table_ref} "
        f"WHERE {quoted_col} IS NOT NULL "
        f"GROUP BY {q(bin_alias)} "
        f"ORDER BY MIN({quoted_col}) ASC"
    )

    if use_y and agg_upper != "COUNT":
        title = f"{agg_upper.capitalize()} of {y_col} by {col_name} (interval: {interval_val})"
    else:
        title = f"Histogram of {col_name} (interval: {interval_val})"

    return {"sql": sql, "x_key": bin_alias, "y_key": y_alias, "title": title}

