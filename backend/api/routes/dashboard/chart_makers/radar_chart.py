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
    theta_key: str | None,
    r_key: str | None,
) -> tuple:
    if df.empty:
        return False, "No data returned."
    if not theta_key or theta_key not in df.columns:
        return False, f"Expected theta (category) column '{theta_key}' not found (available: {list(df.columns)})."
    if not r_key or r_key not in df.columns:
        return False, f"Expected radial (value) column '{r_key}' not found (available: {list(df.columns)})."
    if df[theta_key].isna().all():
        return False, f"The category column '{theta_key}' contains only NULL values."
    if df[r_key].isna().all():
        return False, f"The value column '{r_key}' contains only NULL values."
    clean_df = df.dropna(subset=[theta_key, r_key])
    if len(clean_df) < 3:
        return False, f"Insufficient data — only {len(clean_df)} points found. At least 3 are required for polar shapes."
    col_r = clean_df[r_key]
    if pd.api.types.is_datetime64_any_dtype(col_r) or pd.api.types.is_timedelta64_dtype(col_r):
        return False, f"Radial value column '{r_key}' contains datetime/timedelta values instead of numbers."
    return True, ""


def _make_chart_html(df: pd.DataFrame, comp: dict) -> tuple:
    """
    Supports two input shapes from the planner:
      - Wide format: entity_key + metrics_keys=["m1","m2","m3"] — melted to long format.
        Each metric becomes a point on the radar axis; each entity gets its own polygon.
      - Two-column format: label_key/x_key (theta) + value_key/y_key (r) already long.
    """
    try:
        entity_key = comp.get("entity_key")
        metrics_keys = comp.get("metrics_keys")  # planner: array of metric aliases (wide format)
        color_key = None

        # Planner wide-format: entity_key + metrics_keys[] → melt to long for px.line_polar(color=entity)
        if entity_key and metrics_keys and isinstance(metrics_keys, list) and len(metrics_keys) > 0:
            entity_key = _resolve_column(df, entity_key)
            resolved_metrics = [_resolve_column(df, k) for k in metrics_keys]
            resolved_metrics = [k for k in resolved_metrics if k in df.columns]

            if not resolved_metrics:
                logger.error(
                    f"[radar-chart] MELT FAILED id='{comp.get('id')}' — "
                    f"none of metrics_keys {metrics_keys} matched columns {list(df.columns)}"
                )
                return "", f"{_INVALID_DATA_PREFIX}None of the metric columns {metrics_keys} found in SQL output {list(df.columns)}."

            if entity_key not in df.columns:
                logger.error(
                    f"[radar-chart] MELT FAILED id='{comp.get('id')}' — "
                    f"entity_key '{entity_key}' not in columns {list(df.columns)}"
                )
                return "", f"{_INVALID_DATA_PREFIX}Entity column '{entity_key}' not found in SQL output."

            df = df.melt(id_vars=[entity_key], value_vars=resolved_metrics, var_name="metric", value_name="value")
            theta_key = "metric"
            r_key = "value"
            color_key = entity_key
        else:
            # Fallback: two-column format
            theta_key = _resolve_column(df,
                comp.get("label_key") or comp.get("x_key") or comp.get("_x_key") or comp.get("theta_key"))
            r_key = _resolve_column(df,
                comp.get("value_key") or comp.get("y_key") or comp.get("_y_key") or comp.get("r_key"))

        is_valid, err = _validate_chart_data(df, theta_key, r_key)
        if not is_valid:
            logger.error(f"[radar-chart] VALIDATION FAILED id='{comp.get('id')}' | {err}")
            return "", f"{_INVALID_DATA_PREFIX}{err}"

        labels = {
            theta_key: _readable_label(theta_key),
            r_key: _readable_label(r_key),
        }

        fig = px.line_polar(df, r=r_key, theta=theta_key, color=color_key, line_close=True,
                            labels=labels, color_discrete_sequence=px.colors.qualitative.Safe)
        fig.update_layout(
            template="plotly_white",
            margin=dict(l=40, r=40, t=30, b=40),
            polar=dict(
                radialaxis=dict(showticklabels=True, gridcolor="rgba(0,0,0,0.05)"),
                angularaxis=dict(gridcolor="rgba(0,0,0,0.05)"),
            ),
        )
        html = fig.to_html(include_plotlyjs="cdn", full_html=False, config={"responsive": True})
        logger.info(f"[radar-chart] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}' rows={len(df)}")
        return html, ""
    except Exception as e:
        logger.error(f"[radar-chart] EXCEPTION id='{comp.get('id')}' title='{comp.get('title')}' | {e}")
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
        "id":            comp.get("id", "unknown"),
        "type":          comp.get("type", "radar_chart"),
        "title":         comp.get("title", ""),
        "size":          comp.get("size", "medium"),
        "icon":          comp.get("icon"),
        "error":         None,
        "_sql":          None,
        "_entity_key":   comp.get("entity_key"),
        "_metrics_keys": comp.get("metrics_keys"),
        "_theta_key":    comp.get("label_key") or comp.get("x_key") or comp.get("_x_key"),
        "_r_key":        comp.get("value_key") or comp.get("y_key") or comp.get("_y_key"),
        "_format":       comp.get("format") or comp.get("_format"),
        "_time_column":  comp.get("time_column") or comp.get("_time_column"),
        "filter":        comp.get("filter"),
    }

    comp_type = comp.get("type", "radar_chart")
    sql = (comp.get("_sql") or comp.get("sql", "")).strip()
    if _schema_cfg is None:
        _schema_cfg = load_cleaning_config(org_id, db_id)

    if not sql:
        logger.error(f"[radar-chart-exec] NO SQL id='{comp.get('id')}'")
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
        logger.error(f"[radar-chart-exec] SQL ERROR id='{comp.get('id')}' | {exec_error[:200]}")
        result["error"] = exec_error
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_error",
                      total_elapsed_ms=int(comp_elapsed * 1000), error_msg=exec_error[:500])
        return result

    df = pd.DataFrame(rows) if rows else pd.DataFrame()
    _merged = {**comp, "cleaning_config": {**_schema_cfg, **comp.get("cleaning_config", {})}} if _schema_cfg else comp
    df = preprocess_dataframe(df, _merged)

    if df.empty:
        logger.error(f"[radar-chart-exec] NO DATA id='{comp.get('id')}' title='{comp.get('title')}'")
        result["error"] = "No data returned."
        return result

    html, chart_error = _make_chart_html(df, comp)
    comp_elapsed = time.perf_counter() - comp_start

    if not html and chart_error.startswith(_INVALID_DATA_PREFIX):
        clean_err = chart_error[len(_INVALID_DATA_PREFIX):]
        logger.error(f"[radar-chart-exec] INVALID DATA id='{comp.get('id')}' | {clean_err}")
        result["error"] = clean_err
        return result

    if html:
        result["plotly_html"] = html
        logger.info(f"[radar-chart-exec] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}'")
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_success",
                      total_elapsed_ms=int(comp_elapsed * 1000))
    else:
        alias_info = f"entity_key='{comp.get('entity_key')}', metrics_keys={comp.get('metrics_keys')}"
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
                    logger.info(f"[radar-chart-exec] REPAIRED id='{comp.get('id')}'")
                    _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                                  comp_type=comp_type, event="chart_repaired",
                                  error_msg=chart_error[:300] if chart_error else "")
                    return result
        logger.error(f"[radar-chart-exec] REPAIR FAILED id='{comp.get('id')}' | {chart_error}")
        result["error"] = f"Chart generation failed: {chart_error}" if chart_error else "Chart generation failed."

    return result
