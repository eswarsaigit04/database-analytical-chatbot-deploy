import time
import pandas as pd
import plotly.graph_objects as go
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
    x_key: str | None,
    bar_key: str | None,
    line_key: str | None,
) -> tuple:
    if df.empty:
        return False, "No data returned."
    if not x_key or x_key not in df.columns:
        return False, f"Expected x-axis column '{x_key}' not found (available: {list(df.columns)})."
    if not bar_key or bar_key not in df.columns:
        return False, f"Expected bar y-axis column '{bar_key}' not found (available: {list(df.columns)})."
    if not line_key or line_key not in df.columns:
        return False, f"Expected line y-axis column '{line_key}' not found (available: {list(df.columns)})."
    if df[x_key].isna().all():
        return False, f"The x-axis column '{x_key}' contains only NULL values."
    if df[bar_key].isna().all():
        return False, f"The bar value column '{bar_key}' contains only NULL values."
    if df[line_key].isna().all():
        return False, f"The line value column '{line_key}' contains only NULL values."
    clean_df = df.dropna(subset=[x_key, bar_key, line_key])
    if len(clean_df) < 1:
        return False, "No valid non-null rows remaining in the dataset."
    return True, ""


def _make_chart_html(df: pd.DataFrame, comp: dict) -> tuple:
    try:
        x_key = comp.get("x_key") or comp.get("_x_key")
        bar_key = comp.get("bar_key") or comp.get("y_key") or comp.get("_y_key") or comp.get("y_bar_key")
        line_key = comp.get("line_key") or comp.get("y_line_key") or comp.get("value_key")

        x_key = _resolve_column(df, x_key)

        numeric_cols = [c for c in df.select_dtypes(include="number").columns if c != x_key]

        if not bar_key or _resolve_column(df, bar_key) not in df.columns:
            bar_key = numeric_cols[0] if len(numeric_cols) > 0 else None
            if not bar_key:
                logger.error(f"[combo-chart] NO BAR KEY id='{comp.get('id')}' columns={list(df.columns)}")
                return "", f"{_INVALID_DATA_PREFIX}No numeric column found for bar axis."
        else:
            bar_key = _resolve_column(df, bar_key)

        if not line_key or _resolve_column(df, line_key) not in df.columns or _resolve_column(df, line_key) == bar_key:
            line_key = numeric_cols[1] if len(numeric_cols) > 1 else (numeric_cols[0] if len(numeric_cols) > 0 else None)
            if not line_key:
                logger.error(f"[combo-chart] NO LINE KEY id='{comp.get('id')}' columns={list(df.columns)}")
                return "", f"{_INVALID_DATA_PREFIX}No second numeric column found for line axis."
        else:
            line_key = _resolve_column(df, line_key)

        is_valid, err = _validate_chart_data(df, x_key, bar_key, line_key)
        if not is_valid:
            logger.error(f"[combo-chart] VALIDATION FAILED id='{comp.get('id')}' | {err}")
            return "", f"{_INVALID_DATA_PREFIX}{err}"

        bar_label = comp.get("bar_label") or _readable_label(bar_key)
        line_label = comp.get("line_label") or _readable_label(line_key)

        fig = go.Figure()
        fig.add_trace(go.Bar(x=df[x_key], y=df[bar_key], name=bar_label,
                             marker_color="#6366f1", opacity=0.85))
        fig.add_trace(go.Scatter(x=df[x_key], y=df[line_key], name=line_label,
                                 line=dict(color="#10b981", width=3), yaxis="y2", mode="lines+markers"))
        fig.update_layout(
            template="plotly_white",
            margin=dict(l=45, r=45, t=30, b=40),
            hovermode="x unified",
            xaxis=dict(title=_readable_label(x_key), showgrid=True, gridcolor="rgba(0,0,0,0.05)"),
            yaxis=dict(title=bar_label, showgrid=True, gridcolor="rgba(0,0,0,0.05)"),
            yaxis2=dict(title=line_label, overlaying="y", side="right", showgrid=False),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        html = fig.to_html(include_plotlyjs="cdn", full_html=False, config={"responsive": True})
        logger.info(f"[combo-chart] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}' rows={len(df)}")
        return html, ""
    except Exception as e:
        logger.error(f"[combo-chart] EXCEPTION id='{comp.get('id')}' title='{comp.get('title')}' | {e}")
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
        "type":         comp.get("type", "combo_chart"),
        "title":        comp.get("title", ""),
        "size":         comp.get("size", "medium"),
        "icon":         comp.get("icon"),
        "error":        None,
        "_sql":         None,
        "_x_key":       comp.get("x_key") or comp.get("_x_key"),
        "_bar_key":     comp.get("bar_key") or comp.get("y_bar_key"),
        "_line_key":    comp.get("line_key") or comp.get("y_line_key"),
        "_format":      comp.get("format") or comp.get("_format"),
        "_time_column": comp.get("time_column") or comp.get("_time_column"),
        "filter":       comp.get("filter"),
    }

    comp_type = comp.get("type", "combo_chart")
    sql = (comp.get("_sql") or comp.get("sql", "")).strip()
    if _schema_cfg is None:
        _schema_cfg = load_cleaning_config(org_id, db_id)

    if not sql:
        logger.error(f"[combo-chart-exec] NO SQL id='{comp.get('id')}'")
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
        logger.error(f"[combo-chart-exec] SQL ERROR id='{comp.get('id')}' | {exec_error[:200]}")
        result["error"] = exec_error
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_error",
                      total_elapsed_ms=int(comp_elapsed * 1000), error_msg=exec_error[:500])
        return result

    df = pd.DataFrame(rows) if rows else pd.DataFrame()
    _merged = {**comp, "cleaning_config": {**_schema_cfg, **comp.get("cleaning_config", {})}} if _schema_cfg else comp
    df = preprocess_dataframe(df, _merged)

    if df.empty:
        logger.error(f"[combo-chart-exec] NO DATA id='{comp.get('id')}' title='{comp.get('title')}'")
        result["error"] = "No data returned."
        return result

    html, chart_error = _make_chart_html(df, comp)
    comp_elapsed = time.perf_counter() - comp_start

    if not html and chart_error.startswith(_INVALID_DATA_PREFIX):
        clean_err = chart_error[len(_INVALID_DATA_PREFIX):]
        logger.error(f"[combo-chart-exec] INVALID DATA id='{comp.get('id')}' | {clean_err}")
        result["error"] = clean_err
        return result

    if html:
        result["plotly_html"] = html
        logger.info(f"[combo-chart-exec] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}'")
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_success",
                      total_elapsed_ms=int(comp_elapsed * 1000))
    else:
        alias_info = f"x_key='{comp.get('x_key')}', bar_key='{comp.get('bar_key')}', line_key='{comp.get('line_key')}'"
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
                    logger.info(f"[combo-chart-exec] REPAIRED id='{comp.get('id')}'")
                    _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                                  comp_type=comp_type, event="chart_repaired",
                                  error_msg=chart_error[:300] if chart_error else "")
                    return result
        logger.error(f"[combo-chart-exec] REPAIR FAILED id='{comp.get('id')}' | {chart_error}")
        result["error"] = f"Chart generation failed: {chart_error}" if chart_error else "Chart generation failed."

    return result
