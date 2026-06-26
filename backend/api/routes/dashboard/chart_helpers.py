"""
dashboard/chart_helpers.py
==========================
Plotly chart rendering with two-layer failure recovery:
  Layer 1 — _resolve_column: column auto-heal (no LLM, zero latency)
  Layer 2 — _repair_chart in sql_helpers: LLM alias rewrite (called by executor)

Also contains KPI formatting helpers.
"""

import re

import pandas as pd
import plotly.express as px

from utils.logger import logger
from . import context


# ---------------------------------------------------------------------------
# Label helpers
# ---------------------------------------------------------------------------

def _readable_label(key: str) -> str:
    if not key:
        return ""
    return key.replace("_", " ").title()


# ---------------------------------------------------------------------------
# Layer 1 — Column auto-heal (no LLM)
# ---------------------------------------------------------------------------

def _resolve_column(df: pd.DataFrame, key: str) -> str:
    """
    Find the closest matching column in df for the declared key.

    Order of resolution:
      1. Exact match               → return as-is
      2. Normalised match          → strip non-alphanumeric, lowercase
         e.g. "TotalRevenue" finds "totalrevenue"
      3. No match                  → return original key so Plotly raises
                                     a clear error for Layer 2 to use

    Logs every substitution so alias drift is traceable.
    """
    if not key:
        return key
    if key in df.columns:
        return key

    norm_key = re.sub(r"[^a-z0-9]", "", key.lower())
    for col in df.columns:
        if re.sub(r"[^a-z0-9]", "", str(col).lower()) == norm_key:
            logger.info(f"[chart-heal] auto-resolved column '{key}' → '{col}'")
            return col

    logger.error(
        f"[chart-heal] column '{key}' not found in DataFrame "
        f"(available: {list(df.columns)}) — passing through; expect a render error"
    )
    return key


# ---------------------------------------------------------------------------
# Main chart renderer
# ---------------------------------------------------------------------------

_INVALID_DATA_PREFIX = "[INVALID_DATA] "


def _validate_chart_data(
    df: pd.DataFrame,
    chart_type: str,
    x_key: str | None,
    y_key: str | None,
    label_key: str | None,
    value_key: str | None,
) -> tuple:
    """
    Generic pre-render validation. Called after Layer 1 column auto-heal so
    the resolved key names are checked against the actual DataFrame.

    Returns (is_valid: bool, error_msg: str).
    A falsy is_valid means _make_chart_html returns ("", "[INVALID_DATA] ..."),
    which the executor recognises and skips the LLM repair loop for.
    """
    # ── Empty DataFrame ──────────────────────────────────────────────────────
    if df.empty:
        return False, "No data returned."

    # ── Determine which keys matter for this chart type ──────────────────────
    if chart_type in ("line_chart", "bar_chart", "scatter_chart"):
        primary_x, primary_y = x_key, y_key
    elif chart_type == "histogram":
        primary_x, primary_y = x_key, None
    elif chart_type == "donut_chart":
        primary_x, primary_y = label_key, value_key
    else:
        primary_x, primary_y = x_key, y_key

    relevant = [(primary_x, "x-axis"), (primary_y, "y-axis")]

    # ── Required columns must exist ──────────────────────────────────────────
    for col_name, role in relevant:
        if col_name and col_name not in df.columns:
            return False, (
                f"Expected {role} column '{col_name}' not found "
                f"(available: {list(df.columns)})."
            )

    # ── Key columns must not be entirely NULL ────────────────────────────────
    for col_name, role in relevant:
        if col_name and col_name in df.columns and df[col_name].isna().all():
            return False, f"The {role} column '{col_name}' contains only NULL values."

    # ── Drop rows where either key is NULL before row-count checks ───────────
    drop_cols = [c for c, _ in relevant if c and c in df.columns]
    clean_df  = df.dropna(subset=drop_cols) if drop_cols else df

    # ── Minimum rows ─────────────────────────────────────────────────────────
    if len(clean_df) == 0:
        return False, "All rows were NULL after removing missing values."

    if chart_type == "line_chart" and len(clean_df) < 2:
        return False, (
            f"Insufficient data for a trend chart — only {len(clean_df)} "
            "data point found. At least 2 time periods are required."
        )

    # ── Datetime / timedelta y-axis (SQL returned wrong column type) ─────────
    if primary_y and primary_y in df.columns:
        col = df[primary_y]
        if pd.api.types.is_datetime64_any_dtype(col):
            return False, (
                f"Y-axis column '{primary_y}' contains datetime values instead "
                "of numbers. Use DATEDIFF, EXTRACT(EPOCH), or JULIANDAY to "
                "compute a numeric duration."
            )
        if pd.api.types.is_timedelta64_dtype(col):
            return False, (
                f"Y-axis column '{primary_y}' contains timedelta values instead "
                "of numbers. Use DATEDIFF, EXTRACT(EPOCH), or JULIANDAY to "
                "compute a numeric duration."
            )

    # ── Datetime x-axis collapsed to a single day (raw timestamp column) ─────
    if primary_x and primary_x in df.columns:
        col = df[primary_x]
        if pd.api.types.is_datetime64_any_dtype(col):
            valid = col.dropna()
            if len(valid) >= 2:
                spread_s = (valid.max() - valid.min()).total_seconds()
                if spread_s < 86_400:
                    return False, (
                        f"X-axis column '{primary_x}' has all values within a "
                        "single day — the SQL likely used a raw timestamp. Apply "
                        "DATE_TRUNC / DATE_FORMAT / strftime to bucket by month."
                    )

    # ── Single-value x-axis for categorical charts ────────────────────────────
    if primary_x and primary_x in df.columns and chart_type in ("bar_chart", "donut_chart"):
        n_unique = clean_df[primary_x].nunique()
        if n_unique == 1:
            return False, (
                f"X-axis column '{primary_x}' has only one distinct value — "
                "nothing to compare."
            )

    return True, ""


def _make_chart_html(df: pd.DataFrame, comp: dict) -> tuple:
    """
    Dispatcher: delegates rendering to the appropriate chart_maker module.

    Returns (html: str, error_msg: str).
    scatter_chart is rendered inline here — no dedicated chart_maker file exists for it.
    Lazy import inside the function avoids the circular import caused by chart_makers
    importing _resolve_column / _INVALID_DATA_PREFIX from this module.
    """
    from .chart_makers import (
        make_line_chart, make_area_chart, make_bar_chart,
        make_donut_chart, make_pie_chart, make_histogram,
        make_multi_line_chart, make_combo_chart,
        make_grouped_bar_chart, make_stacked_bar_chart,
        make_horizontal_bar_chart, make_radar_chart,
        make_sunburst_chart, make_map_chart,
    )

    chart_type = comp.get("type", "")

    _DISPATCH = {
        "line_chart":           make_line_chart,
        "area_chart":           make_area_chart,
        "bar_chart":            make_bar_chart,
        "donut_chart":          make_donut_chart,
        "pie_chart":            make_pie_chart,
        "histogram":            make_histogram,
        "multi_line_chart":     make_multi_line_chart,
        "combo_chart":          make_combo_chart,
        # planner emits "group_bar_chart"; file is grouped_bar_chart — both handled
        "group_bar_chart":      make_grouped_bar_chart,
        "grouped_bar_chart":    make_grouped_bar_chart,
        "stacked_bar_chart":    make_stacked_bar_chart,
        "horizontal_bar_chart": make_horizontal_bar_chart,
        "radar_chart":          make_radar_chart,
        "sunburst_chart":       make_sunburst_chart,
        "map_chart":            make_map_chart,
    }

    if chart_type in _DISPATCH:
        html, err = _DISPATCH[chart_type](df, comp)
        return html, err

    # ── scatter_chart — no chart_maker file; rendered inline ────────────────
    if chart_type == "scatter_chart":
        x_key = _resolve_column(df, comp.get("x_key") or comp.get("_x_key"))
        y_key = _resolve_column(df, comp.get("y_key") or comp.get("_y_key"))
        x_label = comp.get("x_label") or comp.get("_x_label")
        y_label = comp.get("y_label") or comp.get("_y_label")

        if df.empty:
            logger.error(f"[scatter] VALIDATION FAILED id='{comp.get('id')}' | No data returned.")
            return "", f"{_INVALID_DATA_PREFIX}No data returned."
        if not x_key or x_key not in df.columns:
            msg = f"Expected x-axis column '{x_key}' not found (available: {list(df.columns)})."
            logger.error(f"[scatter] VALIDATION FAILED id='{comp.get('id')}' | {msg}")
            return "", f"{_INVALID_DATA_PREFIX}{msg}"
        if not y_key or y_key not in df.columns:
            msg = f"Expected y-axis column '{y_key}' not found (available: {list(df.columns)})."
            logger.error(f"[scatter] VALIDATION FAILED id='{comp.get('id')}' | {msg}")
            return "", f"{_INVALID_DATA_PREFIX}{msg}"

        labels = {}
        if x_key:
            labels[x_key] = x_label if x_label else _readable_label(x_key)
        if y_key:
            labels[y_key] = y_label if y_label else _readable_label(y_key)

        try:
            fig = px.scatter(df, x=x_key, y=y_key, labels=labels,
                             color_discrete_sequence=["#6366f1"], opacity=0.65)
            fig.update_traces(marker=dict(size=6))
            fig.update_layout(
                template="plotly_white",
                margin=dict(l=40, r=20, t=20, b=40),
                hovermode="closest",
                xaxis=dict(showgrid=True, gridcolor="rgba(0,0,0,0.05)"),
                yaxis=dict(showgrid=True, gridcolor="rgba(0,0,0,0.05)"),
            )
            html = fig.to_html(include_plotlyjs="cdn", full_html=False,
                               config={"responsive": True})
            logger.info(f"[scatter] SUCCESS id='{comp.get('id')}' title='{comp.get('title')}' rows={len(df)}")
            return html, ""
        except Exception as e:
            logger.error(f"[scatter] EXCEPTION id='{comp.get('id')}' title='{comp.get('title')}' | {e}")
            return "", str(e)

    # ── Unimplemented type ───────────────────────────────────────────────────
    err = f"Unknown chart type: {chart_type!r}"
    logger.error(
        f"[chart-render] NOT IMPLEMENTED — id='{comp.get('id')}' "
        f"type={chart_type!r} title='{comp.get('title')}' | "
        f"No renderer exists for this chart type. Component will not display."
    )
    return "", err


# ---------------------------------------------------------------------------
# KPI helpers
# ---------------------------------------------------------------------------

def _format_kpi_value(raw, fmt: str) -> str:
    if raw is None:
        logger.error(
            f"[kpi-format] raw value is None for fmt='{fmt}' — defaulting display to 0"
        )
    try:
        num = float(raw) if raw is not None else 0.0
    except (ValueError, TypeError):
        logger.error(
            f"[kpi-format] cannot convert raw value {raw!r} (type={type(raw).__name__}) "
            f"to float for fmt='{fmt}' — defaulting display to 0"
        )
        num = 0.0
    if fmt == "currency":
        return f"${num:,.0f}" if abs(num) >= 100 else f"${num:,.2f}"
    if fmt == "percent":
        return f"{num:.1f}%"
    if fmt == "decimal":
        return f"{num:,.2f}"
    return f"{num:,.0f}"


def _render_kpi_html(value_str: str, title: str) -> str:
    css = (
        "html,body{margin:0;padding:0;background:transparent;display:flex;"
        "align-items:center;justify-content:center;height:100%;width:100%;}"
        ".kpi{text-align:center;padding:12px 8px;}"
        ".lbl{font-size:0.72rem;font-weight:600;color:#6b7280;font-family:Inter,sans-serif;"
        "text-transform:uppercase;letter-spacing:0.05em;margin-bottom:4px;}"
        ".val{font-size:1.9rem;font-weight:800;color:#6366f1;"
        "font-family:Inter,sans-serif;line-height:1.1;}"
    )
    safe_t = title.replace("<", "&lt;").replace(">", "&gt;")
    safe_v = value_str.replace("<", "&lt;").replace(">", "&gt;")
    return (
        f'<!DOCTYPE html><html><head><style>{css}</style></head>'
        f'<body><div class="kpi"><div class="lbl">{safe_t}</div>'
        f'<div class="val">{safe_v}</div></div></body></html>'
    )


def _execute_kpi_component(comp: dict, db_id: str, sql: str) -> str:
    """Run KPI SQL directly and return formatted HTML."""
    from tools.sql_execution_tool import SQLExecutionTool
    sql_tool = SQLExecutionTool()
    try:
        rows = sql_tool.run(
            sql,
            lambda: context._cm_get_connection(db_id),
            lambda conn: context._cm_release_connection(db_id, conn),
        )
    except Exception as e:
        logger.error(f"[kpi-sql] id={comp.get('id')} SQL failed: {e}")
        return ""
    if not rows:
        logger.error(
            f"[kpi-sql] id={comp.get('id')} SQL returned no rows — "
            f"KPI will not display. SQL: {sql[:200]}"
        )
        return ""
    raw = list(rows[0].values())[0] if rows[0] else None
    fmt = comp.get("format") or comp.get("_format") or "number"
    result = _render_kpi_html(_format_kpi_value(raw, fmt), comp.get("title", ""))
    logger.info(
        f"[kpi-sql] id={comp.get('id')} title='{comp.get('title')}' "
        f"raw={raw!r} fmt={fmt} → rendered"
    )
    return result
