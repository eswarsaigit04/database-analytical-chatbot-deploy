"""
dashboard/chart_renderer.py
============================
In-process chart rendering with Plotly, plus KPI formatting helpers.

All rendering runs inside the backend process — no CDN issues at the
chart generation step (CDN is only used for the delivered HTML page).
"""

import pandas as pd
import plotly.express as px
import plotly.io as pio

from tools.sql_execution_tool import SQLExecutionTool
from utils.logger import logger


# ---------------------------------------------------------------------------
# Label helpers
# ---------------------------------------------------------------------------

def readable_label(key: str) -> str:
    """Convert a SQL alias like 'total_revenue' into 'Total Revenue'."""
    if not key:
        return ""
    return key.replace("_", " ").title()


# ---------------------------------------------------------------------------
# KPI value formatting
# ---------------------------------------------------------------------------

def format_kpi_value(raw, fmt: str) -> str:
    if raw is None:
        logger.warning(
            f"[kpi-format] raw value is None for fmt='{fmt}' — defaulting display to 0"
        )
    try:
        num = float(raw) if raw is not None else 0.0
    except (ValueError, TypeError):
        logger.warning(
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


def render_kpi_html(value_str: str, title: str) -> str:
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


def execute_kpi_component(comp: dict, db_id: str, sql: str,
                           cm_get_connection, cm_release_connection) -> str:
    """Run KPI SQL directly and return formatted HTML. No subprocess needed."""
    sql_tool = SQLExecutionTool()
    try:
        rows = sql_tool.run(
            sql,
            lambda: cm_get_connection(db_id),
            lambda conn: cm_release_connection(db_id, conn),
        )
    except Exception as e:
        logger.warning(f"[kpi-sql] id={comp.get('id')} SQL failed: {e}")
        return ""
    if not rows:
        logger.warning(
            f"[kpi-sql] id={comp.get('id')} SQL returned no rows — "
            f"KPI will not display. SQL: {sql[:200]}"
        )
        return ""
    raw = list(rows[0].values())[0] if rows[0] else None
    if raw is None:
        logger.warning(
            f"[kpi-sql] id={comp.get('id')} first row returned no values — "
            f"KPI will not display. Row: {rows[0]!r}"
        )
        return ""
    fmt = comp.get("format") or comp.get("_format") or "number"
    formatted = format_kpi_value(raw, fmt)
    logger.info(
        f"[kpi-sql] id={comp.get('id')} title='{comp.get('title')}' "
        f"raw={raw!r} fmt={fmt} → '{formatted}'"
    )
    return render_kpi_html(formatted, comp.get("title", ""))


# ---------------------------------------------------------------------------
# Plotly chart rendering
# ---------------------------------------------------------------------------

def make_chart_html(df: pd.DataFrame, comp: dict) -> str:
    """Render a Plotly chart in-process from a preprocessed DataFrame."""
    chart_type = comp.get("type", "")
    x_key      = comp.get("x_key")     or comp.get("_x_key")
    y_key      = comp.get("y_key")     or comp.get("_y_key")
    label_key  = comp.get("label_key") or comp.get("_label_key")
    value_key  = comp.get("value_key") or comp.get("_value_key")
    nbins      = int(comp.get("_bins") or comp.get("default_bins") or 30)

    labels: dict = {}
    for k in (x_key, y_key, label_key, value_key):
        if k:
            labels[k] = readable_label(k)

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
            logger.error(
                f"[chart-render] NOT IMPLEMENTED — id='{comp.get('id')}' "
                f"type={chart_type!r} title='{comp.get('title')}' | "
                f"No renderer exists for this chart type. Component will not display."
            )
            return ""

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
        html = pio.to_html(fig, full_html=True, include_plotlyjs="cdn",
                           config={"responsive": True, "displayModeBar": False})
        logger.info(
            f"[chart-render] SUCCESS id='{comp.get('id')}' type={chart_type} "
            f"title='{comp.get('title')}' rows={len(df)}"
        )
        return html

    except Exception as e:
        logger.warning(
            f"[chart-render] FAILED id='{comp.get('id')}' type={chart_type} "
            f"title='{comp.get('title')}' df_columns={list(df.columns)} "
            f"keys=x:{x_key} y:{y_key} label:{label_key} value:{value_key} | error: {e}"
        )
        return ""
