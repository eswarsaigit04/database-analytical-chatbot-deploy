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
    x_key: str | None,
    y_key: str | None,
    color_key: str | None,
) -> tuple:
    if df.empty:
        return False, "No data returned."
    if not x_key or x_key not in df.columns:
        return False, f"Expected x-axis column '{x_key}' not found (available: {list(df.columns)})."
    if not y_key or y_key not in df.columns:
        return False, f"Expected y-axis column '{y_key}' not found (available: {list(df.columns)})."
    if not color_key or color_key not in df.columns:
        return False, f"Expected series/color column '{color_key}' not found (available: {list(df.columns)})."
    if df[x_key].isna().all():
        return False, f"The x-axis column '{x_key}' contains only NULL values."
    if df[y_key].isna().all():
        return False, f"The y-axis column '{y_key}' contains only NULL values."
    if df[color_key].isna().all():
        return False, f"The grouping column '{color_key}' contains only NULL values."
    clean_df = df.dropna(subset=[x_key, y_key, color_key])
    if len(clean_df) < 2:
        return False, f"Insufficient data — only {len(clean_df)} valid points found."
    col_y = clean_df[y_key]
    if pd.api.types.is_datetime64_any_dtype(col_y) or pd.api.types.is_timedelta64_dtype(col_y):
        return False, f"Y-axis column '{y_key}' contains datetime/timedelta values instead of numbers."
    return True, ""


def _make_chart_html(df: pd.DataFrame, comp: dict) -> tuple:
    """
    Supports two input shapes from the planner:
      - Wide format: y_keys=["metric1","metric2"] — melted to long format automatically.
      - Long format: y_key + color/series column already in the data.
    """
    try:
        x_key = comp.get("x_key") or comp.get("_x_key")
        y_key = comp.get("y_key") or comp.get("_y_key")
        y_keys = comp.get("y_keys")  # planner: array of metric aliases (wide format)
        color_key = (comp.get("color") or comp.get("_color") or comp.get("series") or
                     comp.get("group_by") or comp.get("legend_key") or comp.get("series_key"))
        x_label_title = comp.get("x_label") or comp.get("_x_label")
        y_label_title = comp.get("y_label") or comp.get("_y_label")
        y_keys_secondary = comp.get("y_keys_secondary") or []

        x_key = _resolve_column(df, x_key)

        # If we have wide format and secondary Y-axis columns, use plotly.graph_objects
        if y_keys and isinstance(y_keys, list) and len(y_keys) > 0:
            resolved_y_keys = [_resolve_column(df, k) for k in y_keys]
            resolved_y_keys = [k for k in resolved_y_keys if k in df.columns]
            
            resolved_sec_keys = [_resolve_column(df, k) for k in y_keys_secondary] if y_keys_secondary else []
            resolved_sec_keys = [k for k in resolved_sec_keys if k in df.columns]
            
            if len(resolved_sec_keys) > 0:
                import plotly.graph_objects as go
                from plotly.subplots import make_subplots
                
                fig = make_subplots(specs=[[{"secondary_y": True}]])
                
                # Premium color palette matching the screenshot / modern design
                colors = ["#00a8ff", "#9c88ff", "#fbc531", "#4cd137", "#e84118", "#487eb0"]
                
                for i, k in enumerate(resolved_y_keys):
                    is_sec = k in resolved_sec_keys
                    color = colors[i % len(colors)]
                    label = _readable_label(k)
                    
                    fig.add_trace(
                        go.Scatter(
                            x=df[x_key],
                            y=df[k],
                            name=label,
                            mode="lines+markers",
                            line=dict(width=2, color=color),
                            marker=dict(size=6, color=color)
                        ),
                        secondary_y=is_sec
                    )
                
                fig.update_layout(
                    template="plotly_white",
                    margin=dict(l=40, r=40, t=20, b=40),
                    hovermode="x unified",
                    xaxis=dict(showgrid=True, gridcolor="rgba(0,0,0,0.05)"),
                    yaxis=dict(showgrid=True, gridcolor="rgba(0,0,0,0.05)"),
                    yaxis2=dict(showgrid=False),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                )
                
                html = fig.to_html(include_plotlyjs="cdn", full_html=False, config={"responsive": True})
                logger.info(f"[multi-line] SUCCESS (dual-y) id='{comp.get('id')}' title='{comp.get('title')}' rows={len(df)}")
                return html, ""

        # Fallback to standard melting / px.line
        if y_keys and isinstance(y_keys, list) and len(y_keys) > 0:
            resolved_y_keys = [_resolve_column(df, k) for k in y_keys]
            resolved_y_keys = [k for k in resolved_y_keys if k in df.columns]
            if not resolved_y_keys:
                logger.error(
                    f"[multi-line] MELT FAILED id='{comp.get('id')}' — "
                    f"none of y_keys {y_keys} matched columns {list(df.columns)}"
                )
                return "", f"{_INVALID_DATA_PREFIX}None of the metric columns {y_keys} found in SQL output {list(df.columns)}."
            if x_key not in df.columns:
                logger.error(f"[multi-line] MELT FAILED id='{comp.get('id')}' — x_key '{x_key}' not in columns {list(df.columns)}")
                return "", f"{_INVALID_DATA_PREFIX}X-axis column '{x_key}' not found for melt operation."
            df = df.melt(id_vars=[x_key], value_vars=resolved_y_keys, var_name="series", value_name="value")
            y_key = "value"
            color_key = "series"
        else:
            y_key = _resolve_column(df, y_key)
            color_key = _resolve_column(df, color_key)

        is_valid, err = _validate_chart_data(df, x_key, y_key, color_key)
        if not is_valid:
            logger.error(f"[multi-line] VALIDATION FAILED id='{comp.get('id')}' | {err}")
            return "", f"{_INVALID_DATA_PREFIX}{err}"

        labels = {
            x_key: x_label_title if x_label_title else _readable_label(x_key),
            y_key: y_label_title if y_label_title else _readable_label(y_key),
            color_key: _readable_label(color_key),
        }

        fig = px.line(df, x=x_key, y=y_key, color=color_key, labels=labels,
                      color_discrete_sequence=px.colors.qualitative.Safe)
        fig.update_traces(line=dict(width=2))
        fig.update_layout(
            template="plotly_white",
            margin=dict(l=40, r=20, t=20, b=40),
            hovermode="x unified",
            xaxis=dict(showgrid=True, gridcolor="rgba(0,0,0,0.05)"),
            yaxis=dict(showgrid=True, gridcolor="rgba(0,0,0,0.05)"),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        html = fig.to_html(include_plotlyjs="cdn", full_html=False, config={"responsive": True})
        logger.info(f"[multi-line] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}' rows={len(df)}")
        return html, ""
    except Exception as e:
        logger.error(f"[multi-line] EXCEPTION id='{comp.get('id')}' title='{comp.get('title')}' | {e}")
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
        "type":         comp.get("type", "multi_line_chart"),
        "title":        comp.get("title", ""),
        "size":         comp.get("size", "medium"),
        "icon":         comp.get("icon"),
        "error":        None,
        "_sql":         None,
        "_x_key":       comp.get("x_key") or comp.get("_x_key"),
        "_y_key":       comp.get("y_key") or comp.get("_y_key"),
        "_y_keys":      comp.get("y_keys"),
        "_color_key":   comp.get("color") or comp.get("_color") or comp.get("series"),
        "_format":      comp.get("format") or comp.get("_format"),
        "_time_column": comp.get("time_column") or comp.get("_time_column"),
        "x_label":      comp.get("x_label") or comp.get("_x_label"),
        "y_label":      comp.get("y_label") or comp.get("_y_label"),
        "filter":       comp.get("filter"),
    }

    comp_type = comp.get("type", "multi_line_chart")
    sql = (comp.get("_sql") or comp.get("sql", "")).strip()
    if _schema_cfg is None:
        _schema_cfg = load_cleaning_config(org_id, db_id)

    if not sql:
        logger.error(f"[multi-line-exec] NO SQL id='{comp.get('id')}'")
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
        logger.error(f"[multi-line-exec] SQL ERROR id='{comp.get('id')}' | {exec_error[:200]}")
        result["error"] = exec_error
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_error",
                      total_elapsed_ms=int(comp_elapsed * 1000), error_msg=exec_error[:500])
        return result

    df = pd.DataFrame(rows) if rows else pd.DataFrame()
    _merged = {**comp, "cleaning_config": {**_schema_cfg, **comp.get("cleaning_config", {})}} if _schema_cfg else comp
    df = preprocess_dataframe(df, _merged)

    if df.empty:
        logger.error(f"[multi-line-exec] NO DATA id='{comp.get('id')}' title='{comp.get('title')}'")
        result["error"] = "No data returned."
        return result

    html, chart_error = _make_chart_html(df, comp)
    comp_elapsed = time.perf_counter() - comp_start

    if not html and chart_error.startswith(_INVALID_DATA_PREFIX):
        clean_err = chart_error[len(_INVALID_DATA_PREFIX):]
        logger.error(f"[multi-line-exec] INVALID DATA id='{comp.get('id')}' | {clean_err}")
        result["error"] = clean_err
        return result

    if html:
        result["plotly_html"] = html
        logger.info(f"[multi-line-exec] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}'")
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_success",
                      total_elapsed_ms=int(comp_elapsed * 1000))
    else:
        alias_info = f"x_key='{comp.get('x_key')}', y_keys={comp.get('y_keys')}, color='{comp.get('color') or comp.get('series', '')}'"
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
                    logger.info(f"[multi-line-exec] REPAIRED id='{comp.get('id')}'")
                    _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                                  comp_type=comp_type, event="chart_repaired",
                                  error_msg=chart_error[:300] if chart_error else "")
                    return result
        logger.error(f"[multi-line-exec] REPAIR FAILED id='{comp.get('id')}' | {chart_error}")
        result["error"] = f"Chart generation failed: {chart_error}" if chart_error else "Chart generation failed."

    return result
