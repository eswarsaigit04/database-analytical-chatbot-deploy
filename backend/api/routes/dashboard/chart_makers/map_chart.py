import time
import pandas as pd
import plotly.express as px
from utils.logger import logger
from storage import dashboard_store
from tools.sql_execution_tool import SQLExecutionTool
from services.preprocessor import preprocess_dataframe
from services.schema_config_builder import load_cleaning_config

from ..sql_helpers import _sanitize_pg_round, _fix_nullif, _strip_limits, _inject_period_where
from ..chart_helpers import _resolve_column, _INVALID_DATA_PREFIX
from ..executor import _run_sql_with_repair


def _validate_chart_data(
    df: pd.DataFrame,
    lat_key: str | None,
    lon_key: str | None,
    location_key: str | None,
) -> tuple:
    if df.empty:
        return False, "No data returned."
    if lat_key and lon_key and lat_key in df.columns and lon_key in df.columns:
        if df[lat_key].isna().all():
            return False, f"The latitude column '{lat_key}' contains only NULL values."
        if df[lon_key].isna().all():
            return False, f"The longitude column '{lon_key}' contains only NULL values."
        return True, ""
    if location_key and location_key in df.columns:
        if df[location_key].isna().all():
            return False, f"The location column '{location_key}' contains only NULL values."
        return True, ""
    return False, "Expected map coordinates (lat/lon) or a location column (country/state/region), but none were found."


def _make_chart_html(df: pd.DataFrame, comp: dict) -> tuple:
    try:
        lat_key = comp.get("lat_key") or comp.get("lat") or comp.get("_lat_key")
        lon_key = comp.get("lon_key") or comp.get("lon") or comp.get("lng") or comp.get("_lon_key")
        # location_key is the planner's field name; also check legacy aliases
        location_key = (comp.get("location_key") or comp.get("location") or
                        comp.get("country") or comp.get("state"))
        # value_key is the planner's metric field; also check color aliases
        color_key = (comp.get("value_key") or comp.get("color") or comp.get("_color") or comp.get("y_key"))

        # Auto-detect coordinate columns
        if not lat_key or not lon_key:
            for col in df.columns:
                c_low = str(col).lower()
                if c_low in ("lat", "latitude"):
                    lat_key = col
                elif c_low in ("lon", "longitude", "lng"):
                    lon_key = col

        # Auto-detect location column
        if not location_key:
            for col in df.columns:
                c_low = str(col).lower()
                if c_low in ("country", "state", "region", "location", "locations", "city"):
                    location_key = col

        lat_key = _resolve_column(df, lat_key) if lat_key else None
        lon_key = _resolve_column(df, lon_key) if lon_key else None
        location_key = _resolve_column(df, location_key) if location_key else None
        color_key = _resolve_column(df, color_key) if color_key else None

        is_valid, err = _validate_chart_data(df, lat_key, lon_key, location_key)
        if not is_valid:
            logger.error(f"[map-chart] VALIDATION FAILED id='{comp.get('id')}' | {err}")
            return "", f"{_INVALID_DATA_PREFIX}{err}"

        if lat_key and lon_key:
            size_key = None
            numeric_cols = list(df.select_dtypes(include="number").columns)
            for nc in numeric_cols:
                if nc not in (lat_key, lon_key, color_key):
                    size_key = nc
                    break
            fig = px.scatter_mapbox(df, lat=lat_key, lon=lon_key, color=color_key, size=size_key,
                                    mapbox_style="carto-positron", zoom=1.5,
                                    color_continuous_scale=px.colors.sequential.Purples)
            fig.update_layout(margin=dict(l=0, r=0, t=0, b=0))
        else:
            loc_mode = "country names"
            first_val = str(df[location_key].dropna().iloc[0]).upper() if not df[location_key].dropna().empty else ""
            if len(first_val) == 2 and first_val.isalpha():
                loc_mode = "USA-states"
            fig = px.choropleth(df, locations=location_key, locationmode=loc_mode, color=color_key,
                                color_continuous_scale=px.colors.sequential.Purples)
            fig.update_layout(
                margin=dict(l=0, r=0, t=0, b=0),
                geo=dict(showframe=False, showcoastlines=True, projection_type="equirectangular"),
            )

        html = fig.to_html(include_plotlyjs="cdn", full_html=False, config={"responsive": True})
        logger.info(f"[map-chart] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}' rows={len(df)}")
        return html, ""
    except Exception as e:
        logger.error(f"[map-chart] EXCEPTION id='{comp.get('id')}' title='{comp.get('title')}' | {e}")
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
        "type":          comp.get("type", "map_chart"),
        "title":         comp.get("title", ""),
        "size":          comp.get("size", "medium"),
        "icon":          comp.get("icon"),
        "error":         None,
        "_sql":          None,
        "_location_key": comp.get("location_key") or comp.get("location"),
        "_lat_key":      comp.get("lat_key") or comp.get("lat"),
        "_lon_key":      comp.get("lon_key") or comp.get("lon"),
        "_value_key":    comp.get("value_key"),
        "_format":       comp.get("format") or comp.get("_format"),
        "_time_column":  comp.get("time_column") or comp.get("_time_column"),
        "filter":        comp.get("filter"),
    }

    comp_type = comp.get("type", "map_chart")
    sql = (comp.get("_sql") or comp.get("sql", "")).strip()
    if _schema_cfg is None:
        _schema_cfg = load_cleaning_config(org_id, db_id)

    if not sql:
        logger.error(f"[map-chart-exec] NO SQL id='{comp.get('id')}'")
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
        logger.error(f"[map-chart-exec] SQL ERROR id='{comp.get('id')}' | {exec_error[:200]}")
        result["error"] = exec_error
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_error",
                      total_elapsed_ms=int(comp_elapsed * 1000), error_msg=exec_error[:500])
        return result

    df = pd.DataFrame(rows) if rows else pd.DataFrame()
    _merged = {**comp, "cleaning_config": {**_schema_cfg, **comp.get("cleaning_config", {})}} if _schema_cfg else comp
    df = preprocess_dataframe(df, _merged)

    if df.empty:
        logger.error(f"[map-chart-exec] NO DATA id='{comp.get('id')}' title='{comp.get('title')}'")
        result["error"] = "No data returned."
        return result

    html, chart_error = _make_chart_html(df, comp)
    comp_elapsed = time.perf_counter() - comp_start

    if not html and chart_error.startswith(_INVALID_DATA_PREFIX):
        clean_err = chart_error[len(_INVALID_DATA_PREFIX):]
        logger.error(f"[map-chart-exec] INVALID DATA id='{comp.get('id')}' | {clean_err}")
        result["error"] = clean_err
        return result

    if html:
        result["plotly_html"] = html
        logger.info(f"[map-chart-exec] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}'")
        _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                      comp_type=comp_type, event="sql_success",
                      total_elapsed_ms=int(comp_elapsed * 1000))
    else:
        alias_info = f"location_key='{comp.get('location_key')}', value_key='{comp.get('value_key', '')}'"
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
                    logger.info(f"[map-chart-exec] REPAIRED id='{comp.get('id')}'")
                    _record_event(org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                                  comp_type=comp_type, event="chart_repaired",
                                  error_msg=chart_error[:300] if chart_error else "")
                    return result
        logger.error(f"[map-chart-exec] REPAIR FAILED id='{comp.get('id')}' | {chart_error}")
        result["error"] = f"Chart generation failed: {chart_error}" if chart_error else "Chart generation failed."

    return result
