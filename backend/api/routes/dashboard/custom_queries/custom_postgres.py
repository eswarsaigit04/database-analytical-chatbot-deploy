def q(ident: str) -> str:
    if not ident or ident == "*":
        return "*"
    if "." in ident:
        parts = ident.split(".")
        return ".".join('"' + p.replace('"', '""') + '"' for p in parts)
    escaped = ident.replace('"', '""')
    return f'"{escaped}"'


def q_alias(ident: str) -> str:
    if not ident or ident == "*":
        return "*"
    escaped = ident.replace('"', '""')
    return f'"{escaped}"'


def join_tables(schema_name: str, join_info) -> str:
    """
    Constructs the JOIN clause(s) for PostgreSQL.
    join_info may be:
      - a single dict  {table1, table2, col1, col2}  → one JOIN
      - a list of such dicts                          → chain of JOINs
    """
    quoted_schema = q(schema_name)
    sch = (quoted_schema + ".") if quoted_schema and quoted_schema != "*" else ""

    # Normalise to list
    links = join_info if isinstance(join_info, list) else [join_info]

    if not links:
        return ""

    # The FROM table is the first table in the first link
    first = links[0]
    t1_raw = first["table1"]
    parts = [f"{sch}{q(t1_raw)}"]

    # Track which tables have been introduced to avoid duplicate JOINs
    seen = {t1_raw}
    for link in links:
        ta_raw, tb_raw = link["table1"], link["table2"]
        c1, c2 = q(link["col1"]), q(link["col2"])
        ta, tb = q(ta_raw), q(tb_raw)
        # Determine which side is new
        if tb_raw not in seen:
            parts.append(f"JOIN {sch}{tb} ON {ta}.{c1} = {tb}.{c2}")
            seen.add(tb_raw)
        elif ta_raw not in seen:
            parts.append(f"JOIN {sch}{ta} ON {tb}.{c2} = {ta}.{c1}")
            seen.add(ta_raw)
        # If both already seen, the link is redundant — skip it

    return " ".join(parts)


def kpi_query_generator(table_name: str, schema_name: str, column_name: str, agg: str, join_info: dict = None) -> str:
    """
    Generates a PostgreSQL query for KPI widgets.
    Uses proper double-quoting for schema, table, and column identifiers.
    """
    quoted_schema = q(schema_name)
    quoted_table = q(table_name)
    quoted_col = q(column_name)

    valid_aggs = {"COUNT", "SUM", "AVG", "MIN", "MAX"}
    agg_func = agg.upper() if agg else "COUNT"
    if agg_func not in valid_aggs:
        agg_func = "COUNT"

    if join_info:
        table_ref = join_tables(schema_name, join_info)
    elif quoted_schema and quoted_schema != "*":
        table_ref = f"{quoted_schema}.{quoted_table}"
    else:
        table_ref = quoted_table

    return f"SELECT {agg_func}({quoted_col}) AS value FROM {table_ref}"


def bar_chart_query_generator(table_name: str, schema_name: str, x_col: str, y_col: str, agg: str, join_info: dict = None) -> dict:
    """
    Generates a PostgreSQL query and keys for Bar Chart widgets.
    Uses proper double-quoting and alias mapping.
    """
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

    if join_info:
        table_ref = join_tables(schema_name, join_info)
    elif quoted_schema and quoted_schema != "*":
        table_ref = f"{quoted_schema}.{quoted_table}"
    else:
        table_ref = quoted_table

    if agg_upper == "NONE":
        sql = f"SELECT {quoted_x} AS {q_alias(x_alias)}, {quoted_y} AS {q_alias(y_alias)} FROM {table_ref} ORDER BY {quoted_x} ASC LIMIT 200"
    else:
        if agg_upper == "COUNT":
            agg_expr = f"COUNT({quoted_y})" if y_col and y_col != "*" else "COUNT(*)"
        else:
            agg_expr = f"{agg_upper}({quoted_y})" if y_col != "*" else f"{agg_upper}(*)"
        sql = f"SELECT {quoted_x} AS {q_alias(x_alias)}, {agg_expr} AS {q_alias(y_alias)} FROM {table_ref} GROUP BY {quoted_x} ORDER BY {quoted_x} ASC LIMIT 200"

    title_y = y_col if (y_col and y_col != "*") else "Items"
    title = f"{agg_upper.capitalize()} of {title_y} by {x_col}" if agg_upper != "NONE" else f"{title_y} by {x_col}"

    return {
        "sql": sql,
        "x_key": x_alias,
        "y_key": y_alias,
        "title": title,
    }


def line_chart_query_generator(table_name: str, schema_name: str, x_col: str, y_col: str, agg: str, join_info: dict = None) -> dict:
    """
    Generates a PostgreSQL query and keys for Line Chart widgets.
    Uses proper double-quoting and alias mapping.
    """
    return bar_chart_query_generator(table_name, schema_name, x_col, y_col, agg, join_info)


def pie_chart_query_generator(table_name: str, schema_name: str, x_col: str, y_col: str, agg: str, join_info: dict = None) -> dict:
    """
    Generates a PostgreSQL query and keys for Pie/Donut Chart widgets.
    Uses proper double-quoting, label/value alias mapping, and orders by value descending with a limit of 50.
    """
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

    if join_info:
        table_ref = join_tables(schema_name, join_info)
    elif quoted_schema and quoted_schema != "*":
        table_ref = f"{quoted_schema}.{quoted_table}"
    else:
        table_ref = quoted_table

    if agg_upper == "NONE":
        sql = f"SELECT {quoted_x} AS {q_alias(x_alias)}, {quoted_y} AS {q_alias(y_alias)} FROM {table_ref} ORDER BY {q_alias(y_alias)} DESC LIMIT 50"
    else:
        if agg_upper == "COUNT":
            agg_expr = f"COUNT({quoted_y})" if y_col and y_col != "*" else "COUNT(*)"
        else:
            agg_expr = f"{agg_upper}({quoted_y})" if y_col != "*" else f"{agg_upper}(*)"
        sql = f"SELECT {quoted_x} AS {q_alias(x_alias)}, {agg_expr} AS {q_alias(y_alias)} FROM {table_ref} GROUP BY {quoted_x} ORDER BY {q_alias(y_alias)} DESC LIMIT 50"

    title_y = y_col if (y_col and y_col != "*") else "Items"
    title = f"{agg_upper.capitalize()} of {title_y} by {x_col}" if agg_upper != "NONE" else f"{title_y} by {x_col}"

    return {
        "sql": sql,
        "label_key": x_alias,
        "value_key": y_alias,
        "title": title,
    }


def table_query_generator(table_name: str, schema_name: str, columns: list, conditions: list, join_info: dict = None) -> str:
    """
    Generates a PostgreSQL query for custom Data Tables.
    Uses proper double-quoting and processes condition where clauses.
    """
    quoted_schema = q(schema_name)
    quoted_table = q(table_name)

    if not columns or columns == ["*"] or (len(columns) == 1 and columns[0] == "*"):
        columns_str = "*"
    else:
        columns_str = ", ".join(q(c) for c in columns)

    if join_info:
        table_ref = join_tables(schema_name, join_info)
    elif quoted_schema and quoted_schema != "*":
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
    join_info: dict = None,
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
    quoted_schema = q(schema_name)
    quoted_table = q(table_name)
    quoted_col = q(agg_col) if agg_col else "*"

    if join_info:
        table_ref = join_tables(schema_name, join_info)
    elif quoted_schema and quoted_schema != "*":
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
    y_col: str = None, agg: str = "COUNT", join_info: dict = None,
) -> dict:
    """
    Generates a PostgreSQL query and keys for Histogram widgets.
    Bins x_col into string ranges (e.g. '0-999') based on interval.
    Optional y_col: if provided, aggregates that column per bin (SUM/AVG/MIN/MAX).
    When y_col is absent or '*', defaults to COUNT(*).
    """
    quoted_schema = q(schema_name)
    quoted_table  = q(table_name)
    quoted_col    = q(col_name)
    interval_val  = float(interval)

    if join_info:
        table_ref = join_tables(schema_name, join_info)
    else:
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

    if interval_val == 1.0:
        bin_expr = f"CAST(FLOOR({quoted_col}) AS VARCHAR)"
    else:
        bin_expr = (
            f"CONCAT(CAST(FLOOR({quoted_col} / {interval_val}) * {interval_val} AS VARCHAR), "
            f"'-', "
            f"CAST(FLOOR({quoted_col} / {interval_val}) * {interval_val} + {interval_val} - 1 AS VARCHAR))"
        )

    sql = (
        f"SELECT "
        f"{bin_expr} AS {q_alias(bin_alias)}, "
        f"{agg_expr} AS {q_alias(y_alias)} "
        f"FROM {table_ref} "
        f"WHERE {quoted_col} IS NOT NULL "
        f"GROUP BY {q_alias(bin_alias)} "
        f"ORDER BY MIN({quoted_col}) ASC"
    )

    if use_y and agg_upper != "COUNT":
        title = f"{agg_upper.capitalize()} of {y_col} by {col_name} (interval: {interval_val})"
    else:
        title = f"Histogram of {col_name} (interval: {interval_val})"

    return {"sql": sql, "x_key": bin_alias, "y_key": y_alias, "title": title}


def multi_line_chart_query_generator(
    table_name: str, schema_name: str, x_col: str, y_cols_config: list, join_info: dict = None
) -> dict:
    """
    Generates a PostgreSQL query and keys for Multi Line Chart widgets.
    y_cols_config: list of dicts: [{"column": str, "agg": str}]
    """
    quoted_schema = q(schema_name)
    quoted_table = q(table_name)
    quoted_x = q(x_col)
    
    if join_info:
        table_ref = join_tables(schema_name, join_info)
    else:
        table_ref = f"{quoted_schema}.{quoted_table}" if (quoted_schema and quoted_schema != "*") else quoted_table
    x_alias = x_col.lower().replace(" ", "_").replace("/", "_").replace("-", "_") if x_col else "label"

    select_items = [f"{quoted_x} AS {q_alias(x_alias)}"]
    y_keys = []
    y_keys_secondary = []
    
    has_agg = False
    
    for item in y_cols_config:
        col = item.get("column", "")
        agg = item.get("agg", "SUM").upper()
        
        quoted_y = q(col)
        col_clean = col.lower().replace(" ", "_").replace("/", "_").replace("-", "_") if (col and col != "*") else ""
        
        if agg == "NONE":
            y_alias = col_clean if col_clean else "value"
            agg_expr = quoted_y
        elif agg == "COUNT":
            y_alias = f"{col_clean}_count" if col_clean else "count"
            agg_expr = f"COUNT({quoted_y})"
            has_agg = True
        elif not col_clean:
            y_alias = agg.lower()
            agg_expr = f"{agg}(*)"
            has_agg = True
        else:
            y_alias = f"{col_clean}_{agg.lower()}"
            agg_expr = f"{agg}({quoted_y})"
            has_agg = True
            
        select_items.append(f"{agg_expr} AS {q_alias(y_alias)}")
        y_keys.append(y_alias)
        if item.get("secondary"):
            y_keys_secondary.append(y_alias)

    select_clause = ", ".join(select_items)
    
    if has_agg:
        sql = f"SELECT {select_clause} FROM {table_ref} GROUP BY {quoted_x} ORDER BY {quoted_x} ASC LIMIT 200"
    else:
        sql = f"SELECT {select_clause} FROM {table_ref} ORDER BY {quoted_x} ASC LIMIT 200"
        
    title = f"Comparison by {x_col}"
    
    return {"sql": sql, "x_key": x_alias, "y_keys": y_keys, "y_keys_secondary": y_keys_secondary, "title": title}


