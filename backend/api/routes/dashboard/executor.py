"""
dashboard/executor.py
=====================
Component execution and dashboard pipeline.

_execute_component  — run one component (SQL → chart HTML or KPI value)
_run_pipeline       — background worker that generates a full dashboard
"""

import math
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
from services.schema_config_builder import load_cleaning_config
from agents.sql_generator_agent import SQLGeneratorAgent
from pipeline.connection_manager import fetch_db_context

from . import context
from .sql_helpers import (
    _sanitize_pg_round, _fix_nullif, _strip_limits, _inject_period_where,
    _compute_schema_fingerprint,
)
from .chart_helpers import _make_chart_html, _INVALID_DATA_PREFIX
from .schema_helpers import (
    _get_schema_tables, _fetch_sample_rows,
    _collect_column_stats, _collect_temporal_coverage,
)


# ---------------------------------------------------------------------------
# KPI value coercion helper
# ---------------------------------------------------------------------------

def _coerce_kpi_float(raw) -> tuple:
    """
    Safely coerce any SQL scalar to (float | None, error_message | None).

    Return contract:
      (float,  None)  — valid numeric value, including 0.0
      (None,   str)   — no usable value; caller must set result["error"]

    Handles:
      None / empty string → (None, "No data returned.")
      bool                → treated as int (True=1, False=0)
      int / float         → direct cast; NaN/Inf → error
      numeric string      → strip currency symbols and commas, then parse
      non-numeric string  → clear error message; never silently returns 0

    Rounds to 3 decimals max to avoid floating-point artifacts (e.g., 22718227.990000002 → 22718227.99)
    """
    if raw is None:
        return None, "No data returned."

    if isinstance(raw, bool):
        return float(raw), None

    if isinstance(raw, (int, float)):
        if math.isnan(raw) or math.isinf(raw):
            return None, f"KPI SQL returned non-finite number ({raw!r}) — check the query for division by zero."
        # Round to 3 decimals to avoid floating-point artifacts
        rounded = round(float(raw), 3)
        return rounded, None

    # String path
    s = str(raw).strip().replace(",", "").lstrip("$£€¥₹")
    if not s:
        return None, "KPI SQL returned an empty value."

    try:
        parsed = float(s)
    except (ValueError, TypeError):
        return None, (
            f"KPI SQL returned a non-numeric value ({raw!r}). "
            "Ensure the query returns a single number, not a date or text."
        )

    if math.isnan(parsed) or math.isinf(parsed):
        return None, f"KPI SQL produced a non-finite result after parsing ({raw!r})."

    # Round to 3 decimals to avoid floating-point artifacts
    rounded = round(parsed, 3)
    return rounded, None


# ---------------------------------------------------------------------------
# SQL execution with chatbot-style retry loop
# ---------------------------------------------------------------------------

MAX_EXEC_RETRIES = 3


def _run_sql_with_repair(
    sql: str,
    comp: dict,
    sql_tool: SQLExecutionTool,
    db_id: str,
    org_id: str,
    db_type: str,
    schema_name: str,
    initial_error: str = None,
) -> tuple:
    """
    Execute SQL with up to MAX_EXEC_RETRIES attempts using the same
    error-injection method as the chatbot's orchestrator:
      - On failure, the real DB error + previous SQL are passed to
        SQLGeneratorAgent so it regenerates a corrected query.

    If initial_error is provided the first attempt skips direct execution
    and goes straight to SQLGeneratorAgent repair — used when SQL ran fine
    but chart rendering failed due to alias mismatches.

    Returns (rows, final_sql, error_str | None).
    """
    current_sql    = sql
    last_error     = initial_error
    _schema_tables = None
    _db_context    = None
    _agent         = None

    for attempt in range(MAX_EXEC_RETRIES):
        needs_repair = (attempt > 0) or (initial_error is not None)

        if needs_repair:
            # Lazy-load schema + DB context once per repair chain
            if _schema_tables is None:
                _schema_tables = _get_schema_tables(org_id, db_id) or []
            if _db_context is None:
                try:
                    _db_context = fetch_db_context(db_id)
                except Exception:
                    _db_context = {}
            if _agent is None:
                _agent = SQLGeneratorAgent()

            # Build a minimal understanding dict from component metadata
            # (mirrors the QueryUnderstanding dict the chatbot passes)
            understanding = {
                "intent":         comp.get("intent", comp.get("title", "")),
                "component_type": comp.get("type", ""),
                "expected_keys":  {
                    k: comp.get(k) or comp.get(f"_{k}")
                    for k in ("x_key", "y_key", "label_key", "value_key")
                    if comp.get(k) or comp.get(f"_{k}")
                },
            }
            try:
                regenerated = _agent.run(
                    query=comp.get("intent", comp.get("title", "")),
                    understanding=understanding,
                    retrieved_schemas=_schema_tables,
                    db_type=db_type,
                    schema_name=schema_name,
                    db_context=_db_context,
                    previous_sql=current_sql,
                    error=last_error,
                )
                if regenerated and regenerated != current_sql:
                    current_sql = regenerated
                    logger.info(
                        f"[sql-repair] id={comp.get('id')} attempt {attempt + 1} "
                        f"regenerated SQL: {current_sql[:120]}"
                    )
                else:
                    break  # LLM returned identical SQL — no point retrying
            except Exception as gen_err:
                logger.warning(
                    f"[sql-repair] id={comp.get('id')} SQLGeneratorAgent failed: {gen_err}"
                )
                break

        try:
            rows = sql_tool.run(
                current_sql,
                lambda: context._cm_get_connection(db_id),
                lambda conn: context._cm_release_connection(db_id, conn),
            )
            return rows, current_sql, None  # success
        except Exception as e:
            last_error = str(e)
            logger.warning(
                f"[sql-repair] id={comp.get('id')} "
                f"exec attempt {attempt + 1}/{MAX_EXEC_RETRIES}: {last_error}"
            )

    return None, current_sql, last_error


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
    _schema_cfg: dict = None,
    _record_event=None,
) -> dict:
    """
    Execute one dashboard component and return a result dict.

    kpi_card    → SQL → kpi_value + kpi_format
    data_table  → SQL → table_data + table_columns
    charts      → SQL → DataFrame → Plotly HTML
                   Layer 1 column auto-heal + Layer 2 LLM chart repair on failure

    Parameters
    ----------
    _schema_cfg : dict, optional
        Pre-loaded schema cleaning config. If None, loads from disk (slower).
        Pass from _run_pipeline to avoid repeated disk I/O.
    _record_event : callable, optional
        Telemetry recorder with the same kwargs as `dashboard_store.log_component_event`.
        When None (legacy callers), falls back to writing each event with its own
        connection. When `_run_pipeline` passes a buffer-appending closure, events
        are batched into a single INSERT at end-of-pipeline — reducing pool pressure
        during the worker fanout.
    """
    if _record_event is None:
        _record_event = dashboard_store.log_component_event
    comp_start = time.perf_counter()
    result = {
        "id":           comp.get("id", "unknown"),
        "type":         comp.get("type", "kpi_card"),
        "title":        comp.get("title", ""),
        "size":         comp.get("size", "medium"),
        "icon":         comp.get("icon"),
        "error":        None,
        "_sql":         None,
        "_python":      comp.get("python") or comp.get("_python"),
        "_x_key":       comp.get("x_key")     or comp.get("_x_key"),
        "_y_key":       comp.get("y_key")     or comp.get("_y_key"),
        "_label_key":   comp.get("label_key") or comp.get("_label_key"),
        "_value_key":   comp.get("value_key") or comp.get("_value_key"),
        "_format":      comp.get("format")    or comp.get("_format"),
        "_time_column": comp.get("time_column") or comp.get("_time_column"),
        "_icon":        comp.get("icon"),
        "_x_label":     comp.get("x_label") or comp.get("_x_label"),
        "_y_label":     comp.get("y_label") or comp.get("_y_label"),
        "x_label":      comp.get("x_label") or comp.get("_x_label"),
        "y_label":      comp.get("y_label") or comp.get("_y_label"),
        "filter":       comp.get("filter"),
    }

    comp_type  = comp.get("type", "")

    sql        = (comp.get("_sql") or comp.get("sql", "")).strip()
    if _schema_cfg is None:
        _schema_cfg = load_cleaning_config(org_id, db_id)

    if not sql:
        result["error"] = "No SQL provided."
        return result

    if db_type == "postgresql":
        sql = _sanitize_pg_round(sql)
    sql = _fix_nullif(sql)

    if not comp.get("_skip_strip_limits"):
        sql = _strip_limits(sql, comp.get("id", "unknown"))

    time_col = comp.get("time_column") or comp.get("_time_column")
    if (
        period != "all" and time_col
        and comp_type in (
            "kpi_card",
            "line_chart", "bar_chart", "scatter_chart", "histogram", "donut_chart",
        )
    ):
        sql = _inject_period_where(sql, time_col, period, db_type)
        logger.info(f"[period-filter] id={comp.get('id')} type={comp_type} period={period}")

    result["_sql"] = sql
    logger.info(
        f"[dashboard-sql] id={comp.get('id')} type={comp_type} "
        f"title='{comp.get('title')}'\n  SQL: {sql[:200]}"
    )

    # ── kpi_card ─────────────────────────────────────────────────────────────
    if comp_type == "kpi_card":
        sql_tool  = SQLExecutionTool()
        sql_start = time.perf_counter()

        rows, sql, exec_error = _run_sql_with_repair(
            sql, comp, sql_tool, db_id, org_id, db_type, schema_name
        )
        result["_sql"] = sql

        if exec_error:
            comp_elapsed = time.perf_counter() - comp_start
            result["kpi_value"]  = None
            result["kpi_format"] = comp.get("format") or comp.get("_format") or "number"
            result["error"]      = exec_error
            logger.warning(f"[dashboard-kpi] id={comp.get('id')} FAILED after retries: {exec_error}")
            _record_event(
                org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                comp_type="kpi_card", event="sql_error",
                total_elapsed_ms=int(comp_elapsed * 1000),
                error_msg=exec_error[:500],
            )
            return result

        sql_elapsed = time.perf_counter() - sql_start

        # Apply preprocessing to KPI data (handles outliers, null values, business rules)
        df = pd.DataFrame(rows) if rows else pd.DataFrame()
        if not df.empty:
            _merged = {**comp, "cleaning_config": {**_schema_cfg, **comp.get("cleaning_config", {})}} if _schema_cfg else comp
            df = preprocess_dataframe(df, _merged)
            rows = df.to_dict(orient="records") if not df.empty else []

        # Safely extract the first scalar from the result set
        if not rows:
            result["error"]     = "KPI query returned no rows."
            result["kpi_value"] = None
        else:
            row_values = list(rows[0].values()) if rows[0] else []
            raw_val    = row_values[0] if row_values else None
            coerced, coerce_err = _coerce_kpi_float(raw_val)
            if coerce_err:
                result["error"]     = coerce_err
                result["kpi_value"] = None
            else:
                result["kpi_value"]  = coerced
                result["kpi_format"] = comp.get("format") or comp.get("_format") or "number"

        comp_elapsed = time.perf_counter() - comp_start
        if not result.get("error"):
            logger.info(
                f"[dashboard-result] id={comp.get('id')} type=kpi_card "
                f"value={result['kpi_value']} format={result.get('kpi_format')} "
                f"sql_elapsed={sql_elapsed:.3f}s total_elapsed={comp_elapsed:.3f}s"
            )
            _record_event(
                org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                comp_type="kpi_card", event="sql_success",
                sql_elapsed_ms=int(sql_elapsed * 1000),
                total_elapsed_ms=int(comp_elapsed * 1000),
            )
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
            # Data tables show raw SQL results — do NOT run preprocess_dataframe.
            # The preprocessor drops rows (sparse, duplicates, outliers) and injects
            # extra columns like `{col}_invalid_value` which corrupt the display.
            df = pd.DataFrame(rows) if rows else pd.DataFrame()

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
                _record_event(
                    org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                    comp_type="data_table", event="sql_success",
                    total_elapsed_ms=int(comp_elapsed * 1000),
                )
        except Exception as e:
            result["error"] = str(e)
            logger.warning(f"[dashboard-sql] id={comp.get('id')} data_table FAILED: {e}")
        return result

    # ── charts ────────────────────────────────────────────────────────────────
    pre_start = time.perf_counter()
    sql_tool  = SQLExecutionTool()
    _merged   = {**comp, "cleaning_config": {**_schema_cfg, **comp.get("cleaning_config", {})}} if _schema_cfg else comp

    rows, sql, exec_error = _run_sql_with_repair(
        sql, comp, sql_tool, db_id, org_id, db_type, schema_name
    )
    result["_sql"] = sql

    if exec_error:
        comp_elapsed = time.perf_counter() - comp_start
        result["error"] = exec_error
        logger.warning(f"[dashboard-sql] id={comp.get('id')} FAILED after retries: {exec_error}")
        _record_event(
            org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
            comp_type=comp_type, event="sql_error",
            total_elapsed_ms=int(comp_elapsed * 1000),
            error_msg=exec_error[:500],
        )
        return result

    df = pd.DataFrame(rows) if rows else pd.DataFrame()
    df = preprocess_dataframe(df, _merged)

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

    # Data validation failure — not a SQL/alias problem, skip repair
    if not html and chart_error.startswith(_INVALID_DATA_PREFIX):
        clean_err = chart_error[len(_INVALID_DATA_PREFIX):]
        result["error"] = clean_err
        logger.warning(f"[chart-validate] id={comp.get('id')} rejected: {clean_err}")
        _record_event(
            org_id=org_id, db_id=db_id, user_id=user_id,
            comp_id=comp.get("id", "?"), comp_type=comp_type,
            event="chart_invalid_data",
            error_msg=clean_err[:300],
            total_elapsed_ms=int(comp_elapsed * 1000),
        )
        return result

    if html:
        result["plotly_html"] = html
        logger.info(
            f"[dashboard-result] id={comp.get('id')} type={comp_type} "
            f"rows={len(df)} pre={pre_elapsed:.2f}s total={comp_elapsed:.2f}s"
        )
        _record_event(
            org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
            comp_type=comp_type, event="sql_success",
            total_elapsed_ms=int(comp_elapsed * 1000),
        )
    else:
        # SQL ran fine but chart couldn't render — alias mismatch between SQL output
        # and declared keys. Feed the mismatch info as an error to SQLGeneratorAgent
        # (same chatbot error-injection pattern) and retry.
        alias_lines = "\n".join(
            f"  SELECT ... AS {v}   ← use '{v}' as the alias, NOT '{k}'"
            for k, v in [
                ("x_key",     comp.get("x_key")     or comp.get("_x_key",     "")),
                ("y_key",     comp.get("y_key")     or comp.get("_y_key",     "")),
                ("label_key", comp.get("label_key") or comp.get("_label_key", "")),
                ("value_key", comp.get("value_key") or comp.get("_value_key", "")),
            ]
            if v
        )
        alias_error = (
            f"Chart rendering failed: {chart_error}. "
            f"SQL returned columns: {list(df.columns)}. "
            f"Rewrite the SQL so the SELECT aliases are EXACTLY these semantic names "
            f"(do NOT use 'x_key', 'y_key', or any other generic placeholder as an alias):\n"
            f"{alias_lines}"
        )
        logger.warning(
            f"[chart-gen] id={comp.get('id')} type={comp_type} alias mismatch "
            f"— retrying with SQLGeneratorAgent | df_columns={list(df.columns)}"
        )
        rows2, sql2, exec_err2 = _run_sql_with_repair(
            sql, comp, sql_tool, db_id, org_id, db_type, schema_name,
            initial_error=alias_error,
        )
        if exec_err2 is None:
            df2 = pd.DataFrame(rows2) if rows2 else pd.DataFrame()
            df2 = preprocess_dataframe(df2, _merged)
            if not df2.empty:
                html2, _ = _make_chart_html(df2, comp)
                if html2:
                    result["plotly_html"] = html2
                    result["_sql"]        = sql2
                    logger.info(f"[chart-repair] id={comp.get('id')} succeeded after alias repair")
                    _record_event(
                        org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
                        comp_type=comp_type, event="chart_repaired",
                        error_msg=chart_error[:300] if chart_error else "",
                    )
                    return result

        result["error"] = f"Chart generation failed: {chart_error}" if chart_error else "Chart generation failed."
        _record_event(
            org_id=org_id, db_id=db_id, user_id=user_id, comp_id=comp.get("id", "?"),
            comp_type=comp_type, event="chart_fail",
            total_elapsed_ms=int((time.perf_counter() - comp_start) * 1000),
            error_msg=str(chart_error or "")[:300],
        )

    return result


# ---------------------------------------------------------------------------
# Cached pipeline — re-executes verified SQL, renders on-the-fly
# ---------------------------------------------------------------------------

def _run_cached_pipeline(
    cached: dict,
    event_q,
    db_id: str,
    org_id: str,
    db_type: str,
    schema_name: str,
    user_id: str,
    pipeline_start: float,
) -> None:
    """
    Re-executes verified SQL from dashboard_llm_configs.verified_components
    and streams freshly rendered components. No LLM calls, no SQL repair loop.
    """
    import threading as _threading

    title      = cached["title"]
    components = cached["components"]
    schema_cfg = load_cleaning_config(org_id, db_id)
    results_map: Dict[int, dict] = {}
    events_buf: list = []
    events_lock = _threading.Lock()

    def _record_event(**kwargs):
        with events_lock:
            events_buf.append(kwargs)

    def _execute_one(idx_comp):
        idx, comp = idx_comp
        return idx, _execute_component(
            comp, db_id, org_id=org_id, db_type=db_type,
            schema_name=schema_name, user_id=user_id,
            _schema_cfg=schema_cfg,
            _record_event=_record_event,
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(_execute_one, (i, c)): i for i, c in enumerate(components)}
        for future in as_completed(futures):
            try:
                idx, rendered = future.result()
                results_map[idx] = rendered
                event_q.put({"type": "component", "component": rendered})
            except Exception as ex:
                logger.error(f"[cached-pipeline] component future failed: {ex}")

    with events_lock:
        snap = list(events_buf)
        events_buf.clear()
    if snap:
        dashboard_store.bulk_log_component_events(snap)

    results = [results_map[i] for i in range(len(components)) if i in results_map]
    dashboard_store.save_dashboard(org_id, db_id, title, results, user_id=user_id)

    elapsed = time.perf_counter() - pipeline_start
    logger.info(
        f"[cached-pipeline] completed | components={len(results)} elapsed={elapsed:.2f}s"
    )
    event_q.put({"type": "done", "title": title, "cached": True})

    _threading.Thread(
        target=lambda: dashboard_store.record_dashboard_view(
            user_id=user_id, org_id=org_id, db_id=db_id,
        ),
        daemon=True,
    ).start()


# ---------------------------------------------------------------------------
# Dashboard pipeline
# ---------------------------------------------------------------------------

def _run_pipeline(org_id, db_id, db_type, schema_name, force_refresh, event_q, SENTINEL, user_id=None):
    """Background worker: generates a full dashboard and streams component events."""
    from agents.dashboard_agent import DashboardAgent

    pipeline_start = time.perf_counter()

    try:
        # Check cache FIRST before any DB writes so cached responses are instant
        if not force_refresh:
            cached = dashboard_store.get_dashboard(org_id, db_id, user_id=user_id)
            if cached:
                logger.info(
                    f"dashboard: cache hit — re-executing SQL for "
                    f"{len(cached['components'])} components (render at fetch time)"
                )
                _run_cached_pipeline(
                    cached, event_q, db_id, org_id, db_type,
                    schema_name, user_id, pipeline_start,
                )
                return

        # Force-refresh path: wipe both execution cache and LLM plan so the
        # full pipeline runs — domain detection → metric planning → SQL writing → execution.
        # Scoped to user_id so only this user's config is cleared.
        if force_refresh:
            dashboard_store.delete_all_dashboard_data(org_id, db_id, user_id=user_id)

        # Analytics writes for non-cached (generation) path — run in background.
        # Combined into one connection via record_dashboard_view.
        import threading as _threading
        _threading.Thread(
            target=lambda: dashboard_store.record_dashboard_view(
                user_id=user_id, org_id=org_id, db_id=db_id,
            ),
            daemon=True,
        ).start()

        tables = _get_schema_tables(org_id, db_id)
        if not tables:
            logger.info(f"dashboard: schema missing for db_id='{db_id}'. Initiating automatic schema extraction...")
            try:
                from pipeline.metadata_pipeline import MetadataPipeline
                from pipeline.db_registry import DBRegistry
                
                db_registry = DBRegistry()
                pipeline = MetadataPipeline(registry=db_registry)
                pipeline.run(
                    db_id=str(db_id),
                    org_id=org_id,
                    db_type=db_type,
                    schema_name=schema_name,
                    user_id=user_id or "",
                )
                tables = _get_schema_tables(org_id, db_id)
                if not tables:
                    event_q.put({"type": "error", "message": "Automatic schema extraction completed but no tables were found."})
                    return
                logger.info(f"dashboard: automatic schema extraction succeeded for db_id='{db_id}'")
            except Exception as e:
                logger.error(f"dashboard: Automatic schema extraction failed for db_id='{db_id}': {e}")
                logger.error(traceback.format_exc())
                event_q.put({"type": "error", "message": f"Automatic schema extraction failed: {str(e)}"})
                return

        fingerprint = _compute_schema_fingerprint(tables)
        token_usage: dict = {}
        cached_llm = None

        generation_lock = _get_generation_lock(org_id, db_id)
        with generation_lock:
            cached_llm = dashboard_store.get_llm_config(org_id, db_id, fingerprint, user_id=user_id)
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

        # Load schema config once for all components (avoid repeated disk I/O)
        schema_cfg = load_cleaning_config(org_id, db_id)

        # Buffered telemetry: workers append events into _events_buf under a lock,
        # and we drain the buffer with a single batched INSERT after fanout
        # completes. This avoids N independent pool acquisitions racing the
        # workers' real work during the parallel phase.
        import threading as _threading
        _events_buf: list = []
        _events_lock = _threading.Lock()

        def _record_event(**kwargs):
            with _events_lock:
                _events_buf.append(kwargs)

        def _execute_one(idx_comp):
            idx, comp = idx_comp
            return idx, _execute_component(
                comp, db_id, org_id=org_id, db_type=db_type,
                schema_name=schema_name, user_id=user_id,
                _schema_cfg=schema_cfg,
                _record_event=_record_event,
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

        # Drain telemetry buffer with one batched INSERT (one pool connection).
        # Snapshot under the lock so any straggler thread can't race the drain.
        with _events_lock:
            _events_snapshot = list(_events_buf)
            _events_buf.clear()
        if _events_snapshot:
            dashboard_store.bulk_log_component_events(_events_snapshot)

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
