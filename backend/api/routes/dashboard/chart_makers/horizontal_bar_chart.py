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
    label_key: str | None,
    value_key: str | None,
) -> tuple:
    if df.empty:
        return False, "No data returned."
    if not label_key or label_key not in df.columns:
        return False, f"Expected category column '{label_key}' not found (available: {list(df.columns)})."
    if not value_key or value_key not in df.columns:
        return False, f"Expected value column '{value_key}' not found (available: {list(df.columns)})."
    if df[label_key].isna().all():
        return False, f"The category column '{label_key}' contains only NULL values."
    if df[value_key].isna().all():
        return False, f"The value column '{value_key}' contains only NULL values."
    clean_df = df.dropna(subset=[label_key, value_key])
    if len(clean_df) < 1:
        return False, "No valid non-null rows remaining in the dataset."
    col_val = clean_df[value_key]
    if pd.api.types.is_datetime64_any_dtype(col_val) or pd.api.types.is_timedelta64_dtype(col_val):
        return False, f"Value column '{value_key}' contains datetime/timedelta values instead of numbers."
    return True, ""


def _make_chart_html(df: pd.DataFrame, comp: dict) -> tuple:
    """
    Planner outputs x_key=metric (numeric bar length), y_key=entity (categorical label).
    Auto-detects which is numeric vs categorical to handle both orientations safely.
    """
    try:
        x_key = comp.get("x_key") or comp.get("_x_key")
        y_key = comp.get("y_key") or comp.get("_y_key")
        x_label_title = comp.get("x_label") or comp.get("_x_label")
        y_label_title = comp.get("y_label") or comp.get("_y_label")

        x_key = _resolve_column(df, x_key)
        y_key = _resolve_column(df, y_key)

        # Determine which column is numeric (bar length) and which is the entity label
        numeric_cols = df.select_dtypes(include="number").columns

        if y_key in numeric_cols:
            value_key, label_key = y_key, x_key
            val_label = y_label_title if y_label_title else _readable_label(y_key)
            lbl_label = x_label_title if x_label_title else _readable_label(x_key)
        else:
            value_key, label_key = x_key, y_key
            val_label = x_label_title if x_label_title else _readable_label(x_key)
            lbl_label = y_label_title if y_label_title else _readable_label(y_key)

        is_valid, err = _validate_chart_data(df, label_key, value_key)
        if not is_valid:
            logger.error(f"[horizontal-bar] VALIDATION FAILED id='{comp.get('id')}' | {err}")
            return "", f"{_INVALID_DATA_PREFIX}{err}"

        labels = {value_key: val_label, label_key: lbl_label}

        fig = px.bar(df, x=value_key, y=label_key, orientation="h", labels=labels,
                     color_discrete_sequence=["#6366f1"])
        
        y_col_type = df[label_key].dtype
        yaxis_opts = dict(showgrid=True, gridcolor="rgba(0,0,0,0.05)")
        if pd.api.types.is_object_dtype(y_col_type) or pd.api.types.is_string_dtype(y_col_type):
            yaxis_opts["type"] = "category"

        fig.update_layout(
            template="plotly_white",
            margin=dict(l=50, r=20, t=20, b=40),
            hovermode="y unified",
            xaxis=dict(showgrid=True, gridcolor="rgba(0,0,0,0.05)", type="linear"),
            yaxis=yaxis_opts,
        )
        html = fig.to_html(include_plotlyjs="cdn", full_html=False, config={"responsive": True})
        logger.info(f"[horizontal-bar] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}' rows={len(df)}")
        return html, ""
    except Exception as e:
        logger.error(f"[horizontal-bar] EXCEPTION id='{comp.get('id')}' title='{comp.get('title')}' | {e}")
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
        "type":         comp.get("type", "horizontal_bar_chart"),
        "title":        comp.get("title", ""),
        "size":         comp.get("size", "medium"),
        "icon":         comp.get("icon"),
        "error":        None,
        "_sql":         None,
        "_x_key":       comp.get("x_key") or comp.get("_x_key"),
        "_y_key":       comp.get("y_key") or comp.get("_y_key"),
        "_format":      comp.get("format") or comp.get("_format"),
        "_time_column": comp.get("time_column") or comp.get("_time_column"),
        "x_label":      comp.get("x_label") or comp.get("_x_label"),
        "y_label":      comp.get("y_label") or comp.get("_y_label"),
        "filter":       comp.get("filter"),
    }

    comp_type = comp.get("type", "horizontal_bar_chart")
    sql = (comp.get("_sql") or comp.get("sql", "")).strip()
    if _schema_cfg is None:
        _schema_cfg = load_cleaning_config(org_id, db_id)

    if not sql:
        logger.error(f"[horizontal-bar-exec] NO SQL id='{comp.get('id')}'")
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
        logger.error(f"[horizontal-bar-exec] SQL ERROR id='{comp.get('id')}' | {exec_error[:200]}")
        result["error"] = exec_error
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_error",
                      total_elapsed_ms=int(comp_elapsed * 1000), error_msg=exec_error[:500])
        return result

    df = pd.DataFrame(rows) if rows else pd.DataFrame()
    _merged = {**comp, "cleaning_config": {**_schema_cfg, **comp.get("cleaning_config", {})}} if _schema_cfg else comp
    df = preprocess_dataframe(df, _merged)

    if df.empty:
        logger.error(f"[horizontal-bar-exec] NO DATA id='{comp.get('id')}' title='{comp.get('title')}'")
        result["error"] = "No data returned."
        return result

    html, chart_error = _make_chart_html(df, comp)
    comp_elapsed = time.perf_counter() - comp_start

    if not html and chart_error.startswith(_INVALID_DATA_PREFIX):
        clean_err = chart_error[len(_INVALID_DATA_PREFIX):]
        logger.error(f"[horizontal-bar-exec] INVALID DATA id='{comp.get('id')}' | {clean_err}")
        result["error"] = clean_err
        return result

    if html:
        result["plotly_html"] = html
        logger.info(f"[horizontal-bar-exec] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}'")
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_success",
                      total_elapsed_ms=int(comp_elapsed * 1000))
    else:
        alias_info = f"x_key='{comp.get('x_key') or comp.get('_x_key', '')}', y_key='{comp.get('y_key') or comp.get('_y_key', '')}'"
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
                    logger.info(f"[horizontal-bar-exec] REPAIRED id='{comp.get('id')}'")
                    _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                                  comp_type=comp_type, event="chart_repaired",
                                  error_msg=chart_error[:300] if chart_error else "")
                    return result
        logger.error(f"[horizontal-bar-exec] REPAIR FAILED id='{comp.get('id')}' | {chart_error}")
        result["error"] = f"Chart generation failed: {chart_error}" if chart_error else "Chart generation failed."

    return result
