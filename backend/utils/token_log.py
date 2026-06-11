"""
utils/token_log.py
==================
Persistent, append-only token usage logger.

Every LLM call writes to three files in backend/token_logs/:

    token_usage.csv       — one CSV row per call (timestamp, step, model, tokens)
    token_summary.json    — running totals overall + by_model + by_step
    llm_calls.log         — full human-readable record: input → output → token count
"""

import csv
import json
import os
import threading
from datetime import datetime

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_LOG_DIR      = os.path.join(os.path.dirname(__file__), "..", "token_logs")
_CSV_PATH     = os.path.join(_LOG_DIR, "token_usage.csv")
_SUMMARY_PATH = os.path.join(_LOG_DIR, "token_summary.json")
_CALL_LOG_PATH = os.path.join(_LOG_DIR, "llm_calls.log")

_CSV_HEADERS = [
    "timestamp",
    "session_id",
    "step_name",
    "model",
    "system_tokens",
    "user_tokens",
    "input_tokens",
    "output_tokens",
    "total_tokens",
]

_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _load_summary() -> dict:
    try:
        with open(_SUMMARY_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_summary(summary: dict) -> None:
    with open(_SUMMARY_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)


def _update_nested(summary: dict, group_key: str, label: str, input_t: int, output_t: int, system_t: int = 0, user_t: int = 0) -> None:
    """Increment totals inside summary[group_key][label]."""
    group = summary.setdefault(group_key, {})
    entry = group.setdefault(label, {
        "calls": 0,
        "system_tokens": 0,
        "user_tokens": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0
    })
    entry["calls"]         += 1
    entry["system_tokens"] += system_t
    entry["user_tokens"]   += user_t
    entry["input_tokens"]  += input_t
    entry["output_tokens"] += output_t
    entry["total_tokens"]  += input_t + output_t


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def log_tokens(
    step_name: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    system_tokens: int = 0,
    user_tokens: int = 0,
    session_id: str = None,
) -> None:
    """
    Record one LLM call to the persistent CSV and summary JSON.

    Args:
        step_name:     Agent / pipeline step label (e.g. "classification_agent").
        model:         Model identifier used for the call.
        input_tokens:  Prompt tokens consumed.
        output_tokens: Completion tokens generated.
        system_tokens: System prompt tokens.
        user_tokens:   User prompt tokens.
        session_id:    Optional session or request identifier.
    """
    total    = input_tokens + output_tokens
    ts       = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    sid      = session_id or "—"
    model    = model or "unknown"
    step_name = step_name or "unknown"

    row = {
        "timestamp":      ts,
        "session_id":     sid,
        "step_name":      step_name,
        "model":          model,
        "system_tokens":  system_tokens,
        "user_tokens":    user_tokens,
        "input_tokens":   input_tokens,
        "output_tokens":  output_tokens,
        "total_tokens":   total,
    }

    with _LOCK:
        try:
            os.makedirs(_LOG_DIR, exist_ok=True)

            # --- CSV append ---
            file_exists = os.path.isfile(_CSV_PATH)
            with open(_CSV_PATH, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=_CSV_HEADERS)
                if not file_exists:
                    writer.writeheader()
                writer.writerow(row)

            # --- Summary update ---
            summary = _load_summary()

            summary["total_calls"]         = summary.get("total_calls",         0) + 1
            summary["total_system_tokens"] = summary.get("total_system_tokens", 0) + system_tokens
            summary["total_user_tokens"]   = summary.get("total_user_tokens",   0) + user_tokens
            summary["total_input_tokens"]  = summary.get("total_input_tokens",  0) + input_tokens
            summary["total_output_tokens"] = summary.get("total_output_tokens", 0) + output_tokens
            summary["total_tokens"]        = summary.get("total_tokens",        0) + total
            summary["last_updated"]        = ts

            _update_nested(summary, "by_model", model,     input_tokens, output_tokens, system_tokens, user_tokens)
            _update_nested(summary, "by_step",  step_name, input_tokens, output_tokens, system_tokens, user_tokens)

            _save_summary(summary)

        except Exception as e:
            # Never crash the caller — logging is best-effort
            try:
                from utils.logger import logger
                logger.warning(f"[token_log] Failed to write token log: {e}")
            except Exception:
                pass


_SEPARATOR = "=" * 80


def log_llm_call(
    step_name: str,
    model: str,
    system_prompt: str,
    human_prompt: str,
    output: str,
    input_tokens: int,
    output_tokens: int,
    system_tokens: int = 0,
    user_tokens: int = 0,
) -> None:
    """
    Append a full human-readable record of one LLM call to llm_calls.log.

    Format per entry:
        ════════════════════════════════════════
        CALL : <step_name>  |  <model>  |  <timestamp>
        ════════════════════════════════════════
        ── INPUT  (input_tokens tokens) ────────
        [SYSTEM]
        <system_prompt>

        [USER]
        <human_prompt>

        ── OUTPUT  (output_tokens tokens) ──────
        <output>

        ── TOKEN COUNT ─────────────────────────
        System : <system_tokens>
        User   : <user_tokens>
        Input  : <input_tokens>
        Output : <output_tokens>
        Total  : <total_tokens>
        ════════════════════════════════════════
    """
    total = input_tokens + output_tokens
    ts    = datetime.utcnow().isoformat(timespec="seconds") + "Z"

    lines = [
        "",
        _SEPARATOR,
        f"CALL : {step_name or 'unknown'}  |  {model or 'unknown'}  |  {ts}",
        _SEPARATOR,
        f"── INPUT  ({input_tokens} tokens | System: {system_tokens} | User: {user_tokens}) {'─' * 20}",
        "[SYSTEM]",
        system_prompt.strip(),
        "",
        "[USER]",
        human_prompt.strip(),
        "",
        f"── OUTPUT  ({output_tokens} tokens) {'─' * 39}",
        output.strip(),
        "",
        f"── TOKEN COUNT {'─' * 64}",
        f"  System : {system_tokens}",
        f"  User   : {user_tokens}",
        f"  Input  : {input_tokens}",
        f"  Output : {output_tokens}",
        f"  Total  : {total}",
        _SEPARATOR,
    ]

    block = "\n".join(lines) + "\n"

    with _LOCK:
        try:
            os.makedirs(_LOG_DIR, exist_ok=True)
            with open(_CALL_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(block)
        except Exception as e:
            try:
                from utils.logger import logger
                logger.warning(f"[token_log] Failed to write llm_calls.log: {e}")
            except Exception:
                pass


def log_dataset_access(
    org_id: str,
    user_id: str,
    display_name: str,
    file_names: list,
    uuid_str: str,
) -> None:
    """
    Logs the path where the backend is taking input files for dataset retrieval.
    Appends to llm_calls.log.
    """
    ts = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    files_str = " & ".join(file_names) if file_names else "no data files"
    msg = f"[{ts}] access_path: dataset_storage/{org_id}/{user_id}/{display_name}/ {files_str} & {uuid_str}.json (schema)\n"
    with _LOCK:
        try:
            os.makedirs(_LOG_DIR, exist_ok=True)
            with open(_CALL_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(msg)
        except Exception:
            pass


_DASHBOARD_LOG_PATH = os.path.join(_LOG_DIR, "dashboard.logs")

def log_dashboard_generation_summary(
    org_id: str,
    db_id: str,
    title: str,
    results: list,
) -> None:
    """
    Append a summary of the dashboard generation execution results to dashboard.logs.
    """
    ts = datetime.utcnow().isoformat(timespec="seconds") + "Z"

    def get_summary(comp_filter):
        subset = [c for c in results if comp_filter(c)]
        total = len(subset)
        failed_list = [c for c in subset if c.get("error") is not None]
        failed = len(failed_list)
        reasons = "; ".join(f"{c.get('id', 'unknown')}: {c.get('error')}" for c in failed_list) if failed_list else "None"
        success = total - failed
        return success, total, failed, reasons

    charts_success, charts_total, charts_failed, charts_reasons = get_summary(lambda c: c.get("type") != "kpi_card")
    kpis_success, kpis_total, kpis_failed, kpis_reasons = get_summary(lambda c: c.get("type") == "kpi_card")
    bar_success, bar_total, bar_failed, bar_reasons = get_summary(lambda c: c.get("type") == "bar_chart")
    line_success, line_total, line_failed, line_reasons = get_summary(lambda c: c.get("type") == "line_chart")
    donut_success, donut_total, donut_failed, donut_reasons = get_summary(lambda c: c.get("type") == "donut_chart")
    scatter_success, scatter_total, scatter_failed, scatter_reasons = get_summary(lambda c: c.get("type") == "scatter_chart")
    hist_success, hist_total, hist_failed, hist_reasons = get_summary(lambda c: c.get("type") == "histogram")
    table_success, table_total, table_failed, table_reasons = get_summary(lambda c: c.get("type") == "data_table")

    lines = [
        f"================================================================================",
        f"[{ts}] DASHBOARD SUMMARY for '{title}' (org_id: {org_id}, db_id: {db_id})",
        f"================================================================================",
        f"{charts_success}/{charts_total} charts obtained, {charts_failed} charts failed why?? {charts_reasons}",
        f"{kpis_success}/{kpis_total} kpis obtained, {kpis_failed} kpis failed why?? {kpis_reasons}",
        f"{bar_success}/{bar_total} barchart obtained, {bar_failed} barcharts failed why?? {bar_reasons}",
        f"{line_success}/{line_total} linechart obtained, {line_failed} linecharts failed why?? {line_reasons}",
        f"{donut_success}/{donut_total} donutchart obtained, {donut_failed} donutcharts failed why?? {donut_reasons}",
        f"{scatter_success}/{scatter_total} scatterchart obtained, {scatter_failed} scattercharts failed why?? {scatter_reasons}",
        f"{hist_success}/{hist_total} histogram obtained, {hist_failed} histograms failed why?? {hist_reasons}",
        f"{table_success}/{table_total} datatable obtained, {table_failed} datatables failed why?? {table_reasons}",
        f"================================================================================",
        ""
    ]
    block = "\n".join(lines) + "\n"

    with _LOCK:
        try:
            os.makedirs(_LOG_DIR, exist_ok=True)
            with open(_DASHBOARD_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(block)
        except Exception:
            pass
