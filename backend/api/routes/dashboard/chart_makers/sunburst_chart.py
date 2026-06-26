import time
import pandas as pd
import plotly.express as px
from utils.logger import logger
from storage import dashboard_store
from tools.sql_execution_tool import SQLExecutionTool
from services.preprocessor import preprocess_dataframe
from services.schema_config_builder import load_cleaning_config

from ..sql_helpers import _sanitize_pg_round, _fix_nullif, _strip_limits, _inject_period_where
from ..chart_helpers import _resolve_column, _readable_label, _INVALID_DATA_PREFIX
from ..executor import _run_sql_with_repair


def _validate_chart_data(
    df: pd.DataFrame,
    path_keys: list,
    value_key: str | None,
) -> tuple:
    if df.empty:
        return False, "No data returned."
    if not path_keys or len(path_keys) == 0:
        return False, "Expected hierarchical path columns for sunburst, but none were configured or found."
    for pk in path_keys:
        if pk not in df.columns:
            return False, f"Expected hierarchical path column '{pk}' not found (available: {list(df.columns)})."
    if not value_key or value_key not in df.columns:
        return False, f"Expected numeric value column '{value_key}' not found (available: {list(df.columns)})."
    for pk in path_keys:
        if df[pk].isna().all():
            return False, f"The path column '{pk}' contains only NULL values."
    if df[value_key].isna().all():
        return False, f"The value column '{value_key}' contains only NULL values."
    clean_df = df.dropna(subset=path_keys + [value_key])
    if len(clean_df) < 1:
        return False, "No valid non-null rows remaining in the dataset."
    col_val = clean_df[value_key]
    if pd.api.types.is_datetime64_any_dtype(col_val) or pd.api.types.is_timedelta64_dtype(col_val):
        return False, f"Value column '{value_key}' contains datetime/timedelta values instead of numbers."
    return True, ""


def _make_chart_html(df: pd.DataFrame, comp: dict) -> tuple:
    """
    Planner outputs outer_key + inner_key + value_key (two-level hierarchy).
    Also accepts a path list directly via comp["path"] for custom configurations.
    """
    try:
        # Resolve path keys — planner uses outer_key + inner_key; fallback to path list
        path_keys = comp.get("path") or comp.get("_path") or comp.get("path_keys")
        if not path_keys:
            outer = comp.get("outer_key")
            inner = comp.get("inner_key")
            path_keys = [k for k in [outer, inner] if k]

        if isinstance(path_keys, str):
            path_keys = [path_keys]

        value_key = (comp.get("value_key") or comp.get("y_key") or comp.get("_y_key") or
                     comp.get("_value_key") or comp.get("values"))

        # Resolve all path keys against actual columns
        resolved_paths = []
        for pk in (path_keys or []):
            r_pk = _resolve_column(df, pk)
            if r_pk in df.columns:
                resolved_paths.append(r_pk)
            else:
                logger.error(f"[sunburst] PATH KEY MISSING id='{comp.get('id')}' — '{pk}' not in {list(df.columns)}")

        if not resolved_paths:
            logger.error(f"[sunburst] NO PATH KEYS id='{comp.get('id')}' — path_keys={path_keys} outer={comp.get('outer_key')} inner={comp.get('inner_key')}")
            return "", f"{_INVALID_DATA_PREFIX}No valid path columns found. Configured: outer_key='{comp.get('outer_key')}', inner_key='{comp.get('inner_key')}'."

        value_key = _resolve_column(df, value_key)
        if not value_key or value_key not in df.columns:
            # Fallback: first numeric column
            numeric_cols = list(df.select_dtypes(include="number").columns)
            value_key = numeric_cols[0] if numeric_cols else None
            if not value_key:
                logger.error(f"[sunburst] NO VALUE KEY id='{comp.get('id')}' columns={list(df.columns)}")
                return "", f"{_INVALID_DATA_PREFIX}No numeric value column found for sunburst chart."

        is_valid, err = _validate_chart_data(df, resolved_paths, value_key)
        if not is_valid:
            logger.error(f"[sunburst] VALIDATION FAILED id='{comp.get('id')}' | {err}")
            return "", f"{_INVALID_DATA_PREFIX}{err}"

        labels = {value_key: _readable_label(value_key)}
        for rp in resolved_paths:
            labels[rp] = _readable_label(rp)

        fig = px.sunburst(df, path=resolved_paths, values=value_key, labels=labels,
                          color_discrete_sequence=px.colors.qualitative.Pastel)
        fig.update_layout(
            template="plotly_white",
            margin=dict(l=20, r=20, t=20, b=20),
        )
        html = fig.to_html(include_plotlyjs="cdn", full_html=False, config={"responsive": True})
        logger.info(f"[sunburst] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}' rows={len(df)}")
        return html, ""
    except Exception as e:
        logger.error(f"[sunburst] EXCEPTION id='{comp.get('id')}' title='{comp.get('title')}' | {e}")
        return "", str(e)


def _execute_component(
    comp: dict,
    db_id: str,
    org_id: str = "",
    db_type: str = "postgresql",
    period: str = "all",
    schema_name: str = "public",
    user_id: str = None,
    _schema_cfg: dict = None,
    _record_event=None,
) -> dict:
    if _record_event is None:
        _record_event = dashboard_store.log_component_event
    comp_start = time.perf_counter()

    result = {
        "id":           comp.get("id", "unknown"),
        "type":         comp.get("type", "sunburst_chart"),
        "title":        comp.get("title", ""),
        "size":         comp.get("size", "medium"),
        "icon":         comp.get("icon"),
        "error":        None,
        "_sql":         None,
        "_outer_key":   comp.get("outer_key"),
        "_inner_key":   comp.get("inner_key"),
        "_path_keys":   comp.get("path"),
        "_value_key":   comp.get("value_key") or comp.get("y_key"),
        "_format":      comp.get("format") or comp.get("_format"),
        "_time_column": comp.get("time_column") or comp.get("_time_column"),
        "filter":       comp.get("filter"),
    }

    comp_type = comp.get("type", "sunburst_chart")
    sql = (comp.get("_sql") or comp.get("sql", "")).strip()
    if _schema_cfg is None:
        _schema_cfg = load_cleaning_config(org_id, db_id)

    if not sql:
        logger.error(f"[sunburst-exec] NO SQL id='{comp.get('id')}'")
        result["error"] = "No SQL provided."
        return result

    if db_type == "postgresql":
        sql = _sanitize_pg_round(sql)
    sql = _fix_nullif(sql)

    if not comp.get("_skip_strip_limits"):
        sql = _strip_limits(sql, comp.get("id", "unknown"))

    time_col = comp.get("time_column") or comp.get("_time_column")
    if period != "all" and time_col:
        sql = _inject_period_where(sql, time_col, period, db_type)

    result["_sql"] = sql
    sql_tool = SQLExecutionTool()

    rows, sql, exec_error = _run_sql_with_repair(sql, comp, sql_tool, db_id, org_id, db_type, schema_name)
    result["_sql"] = sql

    if exec_error:
        comp_elapsed = time.perf_counter() - comp_start
        logger.error(f"[sunburst-exec] SQL ERROR id='{comp.get('id')}' | {exec_error[:200]}")
        result["error"] = exec_error
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_error",
                      total_elapsed_ms=int(comp_elapsed * 1000), error_msg=exec_error[:500])
        return result

    df = pd.DataFrame(rows) if rows else pd.DataFrame()
    _merged = {**comp, "cleaning_config": {**_schema_cfg, **comp.get("cleaning_config", {})}} if _schema_cfg else comp
    df = preprocess_dataframe(df, _merged)

    if df.empty:
        logger.error(f"[sunburst-exec] NO DATA id='{comp.get('id')}' title='{comp.get('title')}'")
        result["error"] = "No data returned."
        return result

    html, chart_error = _make_chart_html(df, comp)
    comp_elapsed = time.perf_counter() - comp_start

    if not html and chart_error.startswith(_INVALID_DATA_PREFIX):
        clean_err = chart_error[len(_INVALID_DATA_PREFIX):]
        logger.error(f"[sunburst-exec] INVALID DATA id='{comp.get('id')}' | {clean_err}")
        result["error"] = clean_err
        return result

    if html:
        result["plotly_html"] = html
        logger.info(f"[sunburst-exec] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}'")
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_success",
                      total_elapsed_ms=int(comp_elapsed * 1000))
    else:
        alias_info = f"outer_key='{comp.get('outer_key')}', inner_key='{comp.get('inner_key')}', value_key='{comp.get('value_key') or comp.get('y_key', '')}'"
        alias_error = f"Chart rendering failed: {chart_error}. SQL returned columns: {list(df.columns)}. Required aliases: {alias_info}."
        rows2, sql2, exec_err2 = _run_sql_with_repair(sql, comp, sql_tool, db_id, org_id, db_type, schema_name, initial_error=alias_error)
        if exec_err2 is None:
            df2 = pd.DataFrame(rows2) if rows2 else pd.DataFrame()
            df2 = preprocess_dataframe(df2, _merged)
            if not df2.empty:
                html2, _ = _make_chart_html(df2, comp)
                if html2:
                    result["plotly_html"] = html2
                    result["_sql"] = sql2
                    logger.info(f"[sunburst-exec] REPAIRED id='{comp.get('id')}'")
                    _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                                  comp_type=comp_type, event="chart_repaired",
                                  error_msg=chart_error[:300] if chart_error else "")
                    return result
        logger.error(f"[sunburst-exec] REPAIR FAILED id='{comp.get('id')}' | {chart_error}")
        result["error"] = f"Chart generation failed: {chart_error}" if chart_error else "Chart generation failed."

    return result
