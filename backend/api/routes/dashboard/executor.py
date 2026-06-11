"""
dashboard/executor.py
=====================
Component execution and dashboard pipeline.

_execute_component  — run one component (SQL → chart HTML or KPI value)
_run_pipeline       — background worker that generates a full dashboard
"""

import json
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict

import pandas as pd

from utils.logger import logger
from storage import dashboard_store
from tools.sql_execution_tool import SQLExecutionTool
from services.preprocessor import preprocess_dataframe

from . import context
from .sql_helpers import (
    _sanitize_pg_round, _strip_limits, _inject_period_where,
    _repair_sql, _repair_chart, _compute_schema_fingerprint,
)
from .chart_helpers import _make_chart_html
from .schema_helpers import (
    _get_schema_tables, _fetch_sample_rows,
    _collect_column_stats, _collect_temporal_coverage,
)


# ---------------------------------------------------------------------------
# Main component executor
# ---------------------------------------------------------------------------

def _execute_component(
    comp: dict,
    db_id: str,
    org_id: str = "",
    db_type: str = "postgresql",
    period: str = "all",
    schema_name: str = "public",
    user_id: str = None,
) -> dict:
    """
    Execute one dashboard component and return a result dict.

    kpi_card    → SQL → kpi_value + kpi_format
    data_table  → SQL → table_data + table_columns
    charts      → SQL → DataFrame → Plotly HTML
                   Layer 1 column auto-heal + Layer 2 LLM chart repair on failure
    """
    comp_start = time.perf_counter()
    result = {
        "id":           comp.get("id", "unknown"),
        "type":         comp.get("type", "kpi_card"),
        "title":        comp.get("title", ""),
        "size":         comp.get("size", "medium"),
        "error":        None,
        "_sql":         None,
        "_python":      comp.get("python") or comp.get("_python"),
        "_x_key":       comp.get("x_key")     or comp.get("_x_key"),
        "_y_key":       comp.get("y_key")     or comp.get("_y_key"),
        "_label_key":   comp.get("label_key") or comp.get("_label_key"),
        "_value_key":   comp.get("value_key") or comp.get("_value_key"),
        "_format":      comp.get("format")    or comp.get("_format"),
        "_time_column": comp.get("time_column") or comp.get("_time_column"),
        "filter":       comp.get("filter"),
    }

    comp_type = comp.get("type", "")
    sql       = (comp.get("_sql") or comp.get("sql", "")).strip()

    if not sql:
        result["error"] = "No SQL provided."
        return result

    if db_type == "postgresql":
        sql = _sanitize_pg_round(sql)
    sql = _strip_limits(sql, comp.get("id", "unknown"))

    time_col = comp.get("time_column") or comp.get("_time_column")
    if (
        period != "all" and time_col
        and comp_type in ("line_chart", "bar_chart", "scatter_chart", "histogram", "donut_chart")
    ):
        sql = _inject_period_where(sql, time_col, period, db_type)
        logger.info(f"[period-filter] id={comp.get('id')} period={period}")

    result["_sql"] = sql
    logger.info(
        f"[dashboard-sql] id={comp.get('id')} type={comp_type} "
        f"title='{comp.get('title')}'\n  SQL: {sql[:200]}"
    )

    # ── kpi_card ─────────────────────────────────────────────────────────────
    if comp_type == "kpi_card":
        sql_tool  = SQLExecutionTool()
        sql_start = time.perf_counter()
        try:
            rows = sql_tool.run(
                sql,
                lambda: context._cm_get_connection(db_id),
                lambda conn: context._cm_release_connection(db_id, conn),
            )
            sql_elapsed = time.perf_counter() - sql_start
            raw_val = list(rows[0].values())[0] if rows else None
            result["kpi_value"]  = float(raw_val) if raw_val is not None else 0
            result["kpi_format"] = comp.get("format") or comp.get("_format") or "number"
            comp_elapsed = time.perf_counter() - comp_start
            logger.info(
                f"[dashboard-result] id={comp.get('id')} type=kpi_card "
                f"value={result['kpi_value']} format={result['kpi_format']} "
                f"sql_elapsed={sql_elapsed:.3f}s total_elapsed={comp_elapsed:.3f}s"
            )
            dashboard_store.log_component_event(
                org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                comp_type="kpi_card", event="sql_success",
                sql_elapsed_ms=int(sql_elapsed * 1000),
                total_elapsed_ms=int(comp_elapsed * 1000),
            )
        except Exception as e:
            comp_elapsed = time.perf_counter() - comp_start
            result["kpi_value"]  = 0
            result["kpi_format"] = comp.get("format") or comp.get("_format") or "number"
            result["error"] = str(e)
            logger.warning(f"[dashboard-kpi] id={comp.get('id')} FAILED: {e}")
            repaired = _repair_sql(sql, str(e), comp, db_type, schema_name)
            if repaired and repaired != sql and not comp.get("_repair_attempted"):
                comp_copy = dict(comp)
                comp_copy["_sql"] = repaired
                comp_copy["_repair_attempted"] = True
                return _execute_component(comp_copy, db_id, org_id=org_id,
                                          db_type=db_type, period=period, schema_name=schema_name,
                                          user_id=user_id)
        return result

    # ── data_table ────────────────────────────────────────────────────────────
    if comp_type == "data_table":
        try:
            pre_start = time.perf_counter()
            sql_tool  = SQLExecutionTool()
            rows = sql_tool.run(
                sql,
                lambda: context._cm_get_connection(db_id),
                lambda conn: context._cm_release_connection(db_id, conn),
            )
            df = pd.DataFrame(rows) if rows else pd.DataFrame()
            df = preprocess_dataframe(df, comp)

            working_dir = Path("storage") / "dashboard_scripts" / org_id / db_id / comp.get("id", "unknown")
            working_dir.mkdir(parents=True, exist_ok=True)
            df.to_csv(working_dir / "data.csv", index=False)
            (working_dir / "query.sql").write_text(sql, encoding="utf-8")

            pre_elapsed  = time.perf_counter() - pre_start
            comp_elapsed = time.perf_counter() - comp_start

            if df.empty:
                result["error"] = "No data returned."
            else:
                result["table_data"]    = df.to_dict(orient="records")
                result["table_columns"] = list(df.columns)
                logger.info(
                    f"[dashboard-result] id={comp.get('id')} type=data_table "
                    f"rows={len(df)} cols={list(df.columns)} "
                    f"pre={pre_elapsed:.2f}s total={comp_elapsed:.2f}s"
                )
                dashboard_store.log_component_event(
                    org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                    comp_type="data_table", event="sql_success",
                    total_elapsed_ms=int(comp_elapsed * 1000),
                )
        except Exception as e:
            result["error"] = str(e)
            logger.warning(f"[dashboard-sql] id={comp.get('id')} data_table FAILED: {e}")
        return result

    # ── charts ────────────────────────────────────────────────────────────────
    try:
        pre_start = time.perf_counter()
        sql_tool  = SQLExecutionTool()
        rows = sql_tool.run(
            sql,
            lambda: context._cm_get_connection(db_id),
            lambda conn: context._cm_release_connection(db_id, conn),
        )
        df = pd.DataFrame(rows) if rows else pd.DataFrame()
        df = preprocess_dataframe(df, comp)

        working_dir = Path("storage") / "dashboard_scripts" / org_id / db_id / comp.get("id", "unknown")
        working_dir.mkdir(parents=True, exist_ok=True)
        df.to_csv(working_dir / "data.csv", index=False)
        (working_dir / "query.sql").write_text(sql, encoding="utf-8")

        pre_elapsed = time.perf_counter() - pre_start

        if df.empty:
            result["error"] = "No data returned."
            logger.warning(f"[dashboard-result] id={comp.get('id')} type={comp_type} empty DataFrame")
            return result

        html, chart_error = _make_chart_html(df, comp)
        comp_elapsed = time.perf_counter() - comp_start

        if html:
            result["plotly_html"] = html
            logger.info(
                f"[dashboard-result] id={comp.get('id')} type={comp_type} "
                f"rows={len(df)} pre={pre_elapsed:.2f}s total={comp_elapsed:.2f}s"
            )
            dashboard_store.log_component_event(
                org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                comp_type=comp_type, event="sql_success",
                total_elapsed_ms=int(comp_elapsed * 1000),
            )
        else:
            # Layer 1 already ran inside _make_chart_html.
            # Layer 2: LLM rewrites SQL aliases to match declared keys.
            logger.warning(
                f"[chart-gen] id={comp.get('id')} type={comp_type} failed after Layer 1 "
                f"— reason: {chart_error} | df_columns={list(df.columns)}"
            )
            if not comp.get("_chart_repair_attempted"):
                repaired = _repair_chart(
                    sql, chart_error, list(df.columns), comp, db_type, schema_name,
                )
                if repaired and repaired != sql:
                    logger.info(f"[chart-repair] id={comp.get('id')} retrying with repaired SQL")
                    dashboard_store.log_component_event(
                        org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                        comp_type=comp_type, event="chart_repaired",
                        error_msg=chart_error[:300],
                    )
                    comp_copy = dict(comp)
                    comp_copy["_sql"] = repaired
                    comp_copy["_chart_repair_attempted"] = True
                    return _execute_component(
                        comp_copy, db_id, org_id=org_id, db_type=db_type,
                        period=period, schema_name=schema_name, user_id=user_id,
                    )

            result["error"] = f"Chart generation failed: {chart_error}" if chart_error else "Chart generation failed."
            dashboard_store.log_component_event(
                org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                comp_type=comp_type, event="chart_fail",
                total_elapsed_ms=int((time.perf_counter() - comp_start) * 1000),
                error_msg=chart_error[:300] if chart_error else "",
            )

    except Exception as e:
        comp_elapsed = time.perf_counter() - comp_start
        logger.warning(f"[dashboard-sql] id={comp.get('id')} FAILED: {e} elapsed={comp_elapsed:.2f}s")

        if comp.get("_repair_attempted"):
            result["error"] = str(e)
            dashboard_store.log_component_event(
                org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                comp_type=comp_type, event="sql_error",
                total_elapsed_ms=int(comp_elapsed * 1000),
                error_msg=str(e)[:500],
            )
            return result

        repaired = _repair_sql(sql, str(e), comp, db_type, schema_name)
        if repaired and repaired != sql:
            logger.info(f"[sql-repair] id={comp.get('id')} retrying with repaired SQL")
            dashboard_store.log_component_event(
                org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                comp_type=comp_type, event="sql_repaired",
                error_msg=str(e)[:500],
            )
            comp_copy = dict(comp)
            comp_copy["_sql"] = repaired
            comp_copy["_repair_attempted"] = True
            return _execute_component(
                comp_copy, db_id, org_id=org_id, db_type=db_type,
                period=period, schema_name=schema_name, user_id=user_id,
            )

        result["error"] = str(e)
        dashboard_store.log_component_event(
            org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
            comp_type=comp_type, event="sql_error",
            total_elapsed_ms=int(comp_elapsed * 1000),
            error_msg=str(e)[:500],
        )

    return result


# ---------------------------------------------------------------------------
# Dashboard pipeline
# ---------------------------------------------------------------------------

def _run_pipeline(org_id, db_id, db_type, schema_name, force_refresh, event_q, SENTINEL, user_id=None):
    """Background worker: generates a full dashboard and streams component events."""
    from agents.dashboard_agent import DashboardAgent
    from pipeline.connection_manager import fetch_db_context

    pipeline_start = time.perf_counter()
    try:
        # Fire-and-forget: record who triggered this dashboard and touch their session
        dashboard_store.upsert_dashboard_user(user_id=user_id, org_id=org_id)
        dashboard_store.log_user_session(user_id=user_id, org_id=org_id, db_id=db_id)

        if force_refresh:
            dashboard_store.delete_dashboard(org_id, db_id)
            dashboard_store.delete_llm_config(org_id, db_id)
        else:
            cached = dashboard_store.get_dashboard(org_id, db_id)
            if cached:
                elapsed = time.perf_counter() - pipeline_start
                logger.info(
                    f"dashboard: serving {len(cached['components'])} cached components "
                    f"elapsed={elapsed:.3f}s"
                )
                for comp in cached["components"]:
                    event_q.put({"type": "component", "component": comp})
                event_q.put({"type": "done", "title": cached["title"], "cached": True})
                return

        tables = _get_schema_tables(org_id, db_id)
        if not tables:
            event_q.put({"type": "error", "message": "No schema found. Run a schema sync first."})
            return

        fingerprint = _compute_schema_fingerprint(tables)
        token_usage: dict = {}
        cached_llm = None

        generation_lock = _get_generation_lock(org_id, db_id)
        with generation_lock:
            cached_llm = dashboard_store.get_llm_config(org_id, db_id, fingerprint)
            if cached_llm:
                config = cached_llm
                logger.info("dashboard: LLM config cache hit inside lock — skipping LLM")
            else:
                for table in tables:
                    name = table.get("table_name", "")
                    if not name:
                        continue
                    cols = table.get("columns", [])

                    table["sample_rows"] = _fetch_sample_rows(
                        table_name=name, schema_name=schema_name,
                        db_id=db_id, db_type=db_type, n=4, columns=cols,
                    )
                    logger.info(f"dashboard: fetched sample rows for {name}")

                    try:
                        table["column_stats"] = _collect_column_stats(
                            table_name=name, schema_name=schema_name,
                            db_id=db_id, db_type=db_type, columns=cols,
                        )
                        table["row_count"] = table["column_stats"].get("__table__", {}).get("total_rows", 0)
                    except Exception as e:
                        logger.warning(f"dashboard: _collect_column_stats failed for {name}: {e}")
                        table["column_stats"] = {}
                        table["row_count"] = 0

                    date_cols = [
                        c["name"] for c in cols
                        if c.get("name") and any(
                            kw in c.get("type", "").upper()
                            for kw in ("DATE", "TIME", "STAMP")
                        )
                    ]
                    if date_cols:
                        try:
                            table["temporal_coverage"] = _collect_temporal_coverage(
                                table_name=name, schema_name=schema_name,
                                db_id=db_id, db_type=db_type, date_columns=date_cols,
                            )
                        except Exception as e:
                            logger.warning(f"dashboard: _collect_temporal_coverage failed for {name}: {e}")
                            table["temporal_coverage"] = {}

                db_context: dict = {}
                try:
                    db_context = fetch_db_context(db_id)
                    logger.info(
                        f"dashboard: db_context ver={db_context.get('version','')[:50]} "
                        f"col={db_context.get('collation','')} tz={db_context.get('timezone','')}"
                    )
                except Exception as _e:
                    logger.warning(f"dashboard: fetch_db_context failed (non-fatal): {_e}")

                agent  = DashboardAgent()
                config = agent.run(tables, db_type=db_type, schema_name=schema_name, db_context=db_context)
                if not config or not config.get("components"):
                    event_q.put({"type": "error", "message": "AI could not generate a dashboard for this schema."})
                    return

                token_usage = config.pop("token_usage", {})
                dashboard_store.save_llm_config(
                    org_id, db_id, fingerprint,
                    config.get("dashboard_title", "Database Dashboard"),
                    config,
                    user_id=user_id,
                )

        title      = config.get("dashboard_title", "Database Dashboard")
        components = config.get("components", [])
        results_map: Dict[int, dict] = {}

        def _execute_one(idx_comp):
            idx, comp = idx_comp
            return idx, _execute_component(
                comp, db_id, org_id=org_id, db_type=db_type,
                schema_name=schema_name, user_id=user_id,
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(_execute_one, (i, c)): i for i, c in enumerate(components)}
            for future in as_completed(futures):
                try:
                    idx, rendered = future.result()
                    results_map[idx] = rendered
                    event_q.put({"type": "component", "component": rendered})
                except Exception as ex:
                    logger.error(f"dashboard: component future failed: {ex}")

        results = [results_map[i] for i in range(len(components)) if i in results_map]
        dashboard_store.save_dashboard(org_id, db_id, title, results, user_id=user_id)
        total_elapsed = time.perf_counter() - pipeline_start
        logger.info(
            f"dashboard pipeline completed | components={len(results)} | "
            f"total_elapsed={total_elapsed:.2f}s | llm_skipped={cached_llm is not None}"
        )
        event_q.put({"type": "done", "title": title, "cached": False, "token_usage": token_usage})

    except Exception as e:
        total_elapsed = time.perf_counter() - pipeline_start
        logger.error(f"dashboard _run_pipeline error: {e} elapsed={total_elapsed:.2f}s")
        logger.error(traceback.format_exc())
        event_q.put({"type": "error", "message": str(e)})
    finally:
        event_q.put(SENTINEL)


# ---------------------------------------------------------------------------
# Generation lock helper (kept here — used only by _run_pipeline)
# ---------------------------------------------------------------------------

def _get_generation_lock(org_id: str, db_id: str):
    key = f"{org_id}:{db_id}"
    with context._generation_locks_mutex:
        if key not in context._generation_locks:
            import threading
            context._generation_locks[key] = threading.Lock()
        return context._generation_locks[key]
