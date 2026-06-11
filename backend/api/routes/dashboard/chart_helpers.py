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
import plotly.io as pio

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

    return key


# ---------------------------------------------------------------------------
# Main chart renderer
# ---------------------------------------------------------------------------

def _make_chart_html(df: pd.DataFrame, comp: dict) -> tuple:
    """
    Render a Plotly chart in-process from a preprocessed DataFrame.

    Returns (html: str, error_msg: str):
      - Success : (plotly_html, "")
      - Failure : ("",         reason)

    Layer 1 auto-heal runs before every Plotly call: declared keys are
    resolved against actual DataFrame columns so minor alias drift (e.g.
    SQL alias 'total_rev' vs declared 'total_revenue') is fixed without
    any LLM call.
    """
    chart_type = comp.get("type", "")
    x_key      = comp.get("x_key")     or comp.get("_x_key")
    y_key      = comp.get("y_key")     or comp.get("_y_key")
    label_key  = comp.get("label_key") or comp.get("_label_key")
    value_key  = comp.get("value_key") or comp.get("_value_key")
    nbins      = int(comp.get("_bins") or comp.get("default_bins") or 30)

    # ── Layer 1: resolve declared keys against actual DataFrame columns ──────
    x_key     = _resolve_column(df, x_key)
    y_key     = _resolve_column(df, y_key)
    label_key = _resolve_column(df, label_key)
    value_key = _resolve_column(df, value_key)

    labels: dict = {}
    for k in (x_key, y_key, label_key, value_key):
        if k:
            labels[k] = _readable_label(k)

    PALETTE = px.colors.qualitative.Pastel

    try:
        if chart_type == "line_chart":
            fig = px.line(df, x=x_key, y=y_key, labels=labels,
                          color_discrete_sequence=["#6366f1"])
            fig.update_traces(line=dict(width=2.5))

        elif chart_type == "bar_chart":
            fig = px.bar(df, x=x_key, y=y_key, labels=labels,
                         color_discrete_sequence=["#6366f1"])

        elif chart_type == "donut_chart":
            fig = px.pie(df, names=label_key, values=value_key, labels=labels,
                         hole=0.45, color_discrete_sequence=PALETTE)

        elif chart_type == "scatter_chart":
            fig = px.scatter(df, x=x_key, y=y_key, labels=labels,
                             color_discrete_sequence=["#6366f1"], opacity=0.65)
            fig.update_traces(marker=dict(size=6))

        elif chart_type == "histogram":
            fig = px.histogram(df, x=x_key, labels=labels, nbins=nbins,
                               color_discrete_sequence=["#6366f1"])

        else:
            return "", f"Unknown chart type: {chart_type!r}"

        fig.update_layout(
            margin=dict(l=15, r=15, t=15, b=15), autosize=True,
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            font=dict(family="Inter, sans-serif", size=11, color="#374151"),
            legend=dict(orientation="h", yanchor="bottom", y=-0.22,
                        xanchor="center", x=0.5, font=dict(size=10))
            if chart_type == "donut_chart" else dict(font=dict(size=10)),
        )
        fig.update_xaxes(showgrid=True, gridcolor="rgba(0,0,0,0.06)", zeroline=False)
        fig.update_yaxes(showgrid=True, gridcolor="rgba(0,0,0,0.06)", zeroline=False)
        html = pio.to_html(fig, full_html=True, include_plotlyjs=True,
                           config={"responsive": True, "displayModeBar": False})
        return html, ""

    except Exception as e:
        err = str(e)
        logger.warning(
            f"[chart-gen] FAILED title='{comp.get('title')}' type={chart_type} "
            f"df_columns={list(df.columns)} keys=x:{x_key} y:{y_key} "
            f"label:{label_key} value:{value_key} | error: {err}"
        )
        return "", err


# ---------------------------------------------------------------------------
# KPI helpers
# ---------------------------------------------------------------------------

def _format_kpi_value(raw, fmt: str) -> str:
    try:
        num = float(raw) if raw is not None else 0.0
    except (ValueError, TypeError):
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
        logger.warning(f"[kpi-sql] id={comp.get('id')} SQL failed: {e}")
        return ""
    if not rows:
        return ""
    raw = list(rows[0].values())[0] if rows[0] else None
    fmt = comp.get("format") or comp.get("_format") or "number"
    return _render_kpi_html(_format_kpi_value(raw, fmt), comp.get("title", ""))
