"""
dashboard/routes.py
====================
All Flask route handlers for the dashboard API.

Registered on dashboard_blueprint (defined in __init__.py).
"""

import json
import queue
import threading
import time
import traceback

from flask import Response, g, jsonify, request, stream_with_context

from auth.routes import require_auth
from storage import dashboard_store
from utils.logger import logger
from services.schema_config_builder import load_cleaning_config

from . import context
from .executor import _execute_component, _run_pipeline
from .sql_helpers import _inject_period_where, _rebucket_sql, VALID_GRANULARITIES

# Import blueprint from the package __init__ (defined there to avoid circular imports)
from . import dashboard_blueprint


# ---------------------------------------------------------------------------
# SSE helper
# ---------------------------------------------------------------------------

def _sse_response(worker_fn) -> Response:
    """
    Start worker_fn in a daemon thread, read from an event_q, and stream SSE.
    worker_fn receives (event_q, SENTINEL) and is responsible for putting events.
    """
    event_q  = queue.Queue()
    SENTINEL = {"__sentinel__": True}

    threading.Thread(target=worker_fn, args=(event_q, SENTINEL), daemon=True).start()

    def _sse(payload: dict) -> str:
        return f"data: {json.dumps(payload, default=str)}\n\n"

    @stream_with_context
    def _generator():
        yield _sse({"type": "open"})
        while True:
            try:
                evt = event_q.get(timeout=60)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if evt is SENTINEL:
                break
            yield _sse(evt)

    return Response(
        _generator(),
        headers={
            "Content-Type":      "text/event-stream",
            "Cache-Control":     "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection":        "keep-alive",
        },
    )


# ---------------------------------------------------------------------------
# Generate / Refresh
# ---------------------------------------------------------------------------

@dashboard_blueprint.route("/api/dashboard/generate", methods=["POST"])
@require_auth
def generate_dashboard():
    """
    POST /api/dashboard/generate
    Body: { db_id, db_type, schema_name, force_refresh? }
    SSE stream: open → component* → done | error
    """
    data          = request.get_json() or {}
    org_id        = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id       = getattr(g, "user_id", None)
    db_id         = data.get("db_id", "")
    db_type       = data.get("db_type", "postgresql")
    schema_name   = data.get("schema_name", "public")
    force_refresh = bool(data.get("force_refresh", False))

    if not db_id:
        return jsonify({"success": False, "message": "db_id is required"}), 400

    def worker(event_q, SENTINEL):
        _run_pipeline(org_id, db_id, db_type, schema_name, force_refresh, event_q, SENTINEL, user_id=user_id)

    return _sse_response(worker)


@dashboard_blueprint.route("/api/dashboard/refresh", methods=["POST"])
@require_auth
def refresh_dashboard():
    """POST /api/dashboard/refresh — Delete cache then regenerate via SSE."""
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id     = getattr(g, "user_id", None)
    db_id       = data.get("db_id", "")
    db_type     = data.get("db_type") or "postgresql"
    schema_name = data.get("schema_name") or "public"

    if db_id and user_id:
        dashboard_store.delete_all_dashboard_data(org_id, db_id, user_id=user_id)
    else:
        return jsonify({"success": False, "message": "db_id and user_id are required"}), 400

    def worker(event_q, SENTINEL):
        _run_pipeline(org_id, db_id, db_type, schema_name, True, event_q, SENTINEL, user_id=user_id)

    return _sse_response(worker)


# ---------------------------------------------------------------------------
# Filter / Rebucket
# ---------------------------------------------------------------------------

@dashboard_blueprint.route("/api/dashboard/filter", methods=["POST"])
@require_auth
def filter_dashboard():
    """
    POST /api/dashboard/filter
    Body: { db_id, db_type, period }   period: "all" | "1m" | "1y"
    Re-executes cached component SQLs with a period filter. SSE stream.
    """
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id     = getattr(g, "user_id", None)
    db_id       = data.get("db_id", "")
    db_type     = data.get("db_type") or "postgresql"
    schema_name = data.get("schema_name") or "public"
    period      = data.get("period", "all")

    if not db_id:
        return jsonify({"success": False, "message": "db_id is required"}), 400

    cached = dashboard_store.get_dashboard(org_id, db_id, user_id=user_id)
    if not cached:
        return jsonify({"success": False, "message": "No cached dashboard. Generate first."}), 404

    cached_components = cached.get("components", [])
    title             = cached.get("title", "Database Dashboard")
    schema_cfg        = load_cleaning_config(org_id, db_id)

    def worker(event_q, SENTINEL):
        try:
            for comp in cached_components:
                rendered = _execute_component(
                    comp, db_id, org_id=org_id, db_type=db_type,
                    period=period, schema_name=schema_name,
                    _schema_cfg=schema_cfg,
                )
                event_q.put({"type": "component", "component": rendered})
            event_q.put({"type": "done", "title": title, "cached": True})
        except Exception as e:
            logger.error(f"filter_dashboard worker error: {e}")
            logger.error(traceback.format_exc())
            event_q.put({"type": "error", "message": str(e)})
        finally:
            event_q.put(SENTINEL)

    return _sse_response(worker)


@dashboard_blueprint.route("/api/dashboard/rebucket", methods=["POST"])
@require_auth
def rebucket_dashboard():
    """
    POST /api/dashboard/rebucket
    Body: { db_id, db_type, schema_name, granularity, period?, comp_ids? }
    Re-executes time-aware components with a new date-bucketing granularity. SSE.
    """
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id     = getattr(g, "user_id", None)
    db_id       = data.get("db_id", "")
    db_type     = data.get("db_type") or "postgresql"
    schema_name = data.get("schema_name") or "public"
    granularity = data.get("granularity", "month")
    period      = data.get("period", "all")
    comp_ids    = data.get("comp_ids")

    if not db_id:
        return jsonify({"success": False, "message": "db_id is required"}), 400
    if granularity not in VALID_GRANULARITIES:
        return jsonify({"success": False, "message": f"Invalid granularity '{granularity}'"}), 400

    cached = dashboard_store.get_dashboard(org_id, db_id, user_id=user_id)
    if not cached:
        return jsonify({"success": False, "message": "No cached dashboard. Generate first."}), 404

    cached_components = cached.get("components", [])
    title             = cached.get("title", "Database Dashboard")
    schema_cfg        = load_cleaning_config(org_id, db_id)

    def worker(event_q, SENTINEL):
        try:
            for comp in cached_components:
                if comp_ids and comp.get("id") not in comp_ids:
                    continue

                time_col = comp.get("_time_column") or comp.get("time_column")
                sql      = comp.get("_sql", "").strip()

                if not time_col or not sql:
                    # Non-time component (KPI card, static table, etc.) — re-execute
                    # as-is so the frontend receives a fresh copy and stays in sync.
                    rendered = _execute_component(
                        comp, db_id, org_id=org_id, db_type=db_type,
                        period=period, schema_name=schema_name,
                        _schema_cfg=schema_cfg,
                    )
                    event_q.put({"type": "component", "component": rendered})
                    continue

                rebucketed = _rebucket_sql(sql, time_col, granularity, db_type)
                if period != "all" and comp.get("type") in (
                    "line_chart", "bar_chart", "scatter_chart", "histogram", "donut_chart"
                ):
                    rebucketed = _inject_period_where(rebucketed, time_col, period, db_type)

                comp_copy         = dict(comp)
                comp_copy["_sql"] = rebucketed
                comp_copy["sql"]  = rebucketed

                rendered = _execute_component(
                    comp_copy, db_id, org_id=org_id, db_type=db_type,
                    period="all", schema_name=schema_name,
                    _schema_cfg=schema_cfg,
                )
                rendered["_granularity"] = granularity
                event_q.put({"type": "component", "component": rendered})

            event_q.put({"type": "done", "title": title, "cached": True})
        except Exception as e:
            logger.error(f"rebucket_dashboard worker error: {e}")
            logger.error(traceback.format_exc())
            event_q.put({"type": "error", "message": str(e)})
        finally:
            event_q.put(SENTINEL)

    return _sse_response(worker)


# ---------------------------------------------------------------------------
# Filter bins / Filter categories
# ---------------------------------------------------------------------------

@dashboard_blueprint.route("/api/dashboard/filter-bins", methods=["POST"])
@require_auth
def filter_bins_endpoint():
    """
    POST /api/dashboard/filter-bins
    Body: { db_id, db_type, schema_name, comp_id, bins, period? }
    Re-renders a histogram with a different bin count. Returns JSON.
    """
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id     = getattr(g, "user_id", None)
    db_id       = data.get("db_id", "")
    db_type     = data.get("db_type") or "postgresql"
    schema_name = data.get("schema_name") or "public"
    comp_id     = data.get("comp_id", "")
    try:
        bins = int(data.get("bins") or 20)
    except (TypeError, ValueError):
        bins = 20
    period      = data.get("period", "all")

    if not db_id or not comp_id:
        return jsonify({"success": False, "message": "db_id and comp_id are required"}), 400

    cached = dashboard_store.get_dashboard(org_id, db_id, user_id=user_id)
    if not cached:
        return jsonify({"success": False, "message": "No cached dashboard. Generate first."}), 404

    comp = next((c for c in cached.get("components", []) if c.get("id") == comp_id), None)
    if not comp:
        return jsonify({"success": False, "message": f"Component '{comp_id}' not found"}), 404

    comp_copy          = dict(comp)
    comp_copy["_bins"] = bins
    try:
        rendered = _execute_component(
            comp_copy, db_id, org_id=org_id, db_type=db_type,
            period=period, schema_name=schema_name,
        )
        return jsonify({"success": True, "component": rendered})
    except Exception as e:
        logger.error(f"filter_bins_endpoint error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


@dashboard_blueprint.route("/api/dashboard/filter-categories", methods=["POST"])
@require_auth
def filter_categories_endpoint():
    """
    POST /api/dashboard/filter-categories
    Body: { db_id, db_type, schema_name, comp_id, filter_values, period? }
    Re-executes a bar/donut chart filtered to specific category values. Returns JSON.
    filter_values=null means reset to all categories.
    """
    data          = request.get_json() or {}
    org_id        = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id       = getattr(g, "user_id", None)
    db_id         = data.get("db_id", "")
    db_type       = data.get("db_type", "postgresql")
    schema_name   = data.get("schema_name", "public")
    comp_id       = data.get("comp_id", "")
    filter_values = data.get("filter_values")
    period        = data.get("period", "all")

    if not db_id or not comp_id:
        return jsonify({"success": False, "message": "db_id and comp_id are required"}), 400

    cached = dashboard_store.get_dashboard(org_id, db_id, user_id=user_id)
    if not cached:
        return jsonify({"success": False, "message": "No cached dashboard. Generate first."}), 404

    comp = next((c for c in cached.get("components", []) if c.get("id") == comp_id), None)
    if not comp:
        return jsonify({"success": False, "message": f"Component '{comp_id}' not found"}), 404

    sql = comp.get("_sql", "").strip()
    if not sql:
        return jsonify({"success": False, "message": "No SQL stored for this component"}), 400

    cat_key = comp.get("_x_key") or comp.get("x_key") or comp.get("_label_key") or comp.get("label_key")

    def _quote(col: str) -> str:
        return f"`{col}`" if db_type == "mysql" else f'"{col}"'

    if filter_values and cat_key:
        safe_vals    = [str(v).replace("'", "''") for v in filter_values]
        in_clause    = ", ".join(f"'{v}'" for v in safe_vals)
        filtered_sql = (
            f"WITH _cat_filtered AS ({sql}) "
            f"SELECT * FROM _cat_filtered WHERE {_quote(cat_key)} IN ({in_clause})"
        )
    else:
        filtered_sql = sql

    comp_copy         = dict(comp)
    comp_copy["_sql"] = filtered_sql
    comp_copy["sql"]  = filtered_sql

    try:
        rendered = _execute_component(
            comp_copy, db_id, org_id=org_id, db_type=db_type,
            period=period, schema_name=schema_name,
        )
        return jsonify({"success": True, "component": rendered})
    except Exception as e:
        logger.error(f"filter_categories_endpoint error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

@dashboard_blueprint.route("/api/dashboard/status", methods=["GET"])
@require_auth
def dashboard_status():
    """GET /api/dashboard/status?db_id=... — Returns whether a cached dashboard exists."""
    org_id  = getattr(g, "org_id", None) or request.args.get("org_id") or "default"
    user_id = getattr(g, "user_id", None)
    db_id   = request.args.get("db_id") or "default"
    if not db_id:
        return jsonify({"success": False, "message": "db_id is required"}), 400
    status = dashboard_store.get_dashboard_status(org_id, db_id, user_id=user_id)
    return jsonify({"success": True, **status}), 200


# ---------------------------------------------------------------------------
# Live refresh
# ---------------------------------------------------------------------------

@dashboard_blueprint.route("/api/dashboard/live-refresh", methods=["POST"])
@require_auth
def live_refresh_dashboard():
    """
    POST /api/dashboard/live-refresh
    Body: { db_id, db_type, schema_name }
    Re-executes cached SQL sequentially and streams results. Rate-limited.
    """
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id     = getattr(g, "user_id", None)
    db_id       = data.get("db_id", "")
    db_type     = data.get("db_type") or "postgresql"
    schema_name = data.get("schema_name") or "public"

    if not db_id:
        return jsonify({"success": False, "message": "db_id is required"}), 400

    rate_key = f"{org_id}:{db_id}"
    now  = time.monotonic()
    last = context._live_refresh_last.get(rate_key, 0.0)
    if now - last < context._LIVE_REFRESH_MIN_GAP:
        return jsonify({
            "success": False,
            "message": f"Rate limited — wait {context._LIVE_REFRESH_MIN_GAP:.0f}s between live refreshes",
        }), 429
    context._live_refresh_last[rate_key] = now

    cached = dashboard_store.get_dashboard(org_id, db_id, user_id=user_id)
    if not cached:
        return jsonify({"success": False, "message": "No cached dashboard. Generate first."}), 404

    cached_components = cached.get("components", [])
    title             = cached.get("title", "Database Dashboard")

    def worker(event_q, SENTINEL):
        try:
            for comp in cached_components:
                rendered = _execute_component(
                    comp, db_id, org_id=org_id, db_type=db_type,
                    period="all", schema_name=schema_name,
                )
                event_q.put({"type": "component", "component": rendered})
            event_q.put({"type": "done", "title": title, "cached": False})
        except Exception as e:
            logger.error(f"live_refresh_dashboard worker error: {e}")
            logger.error(traceback.format_exc())
            event_q.put({"type": "error", "message": str(e)})
        finally:
            event_q.put(SENTINEL)

    return _sse_response(worker)


# ---------------------------------------------------------------------------
# Chart type preview / update (added by integration patch)
# ---------------------------------------------------------------------------

@dashboard_blueprint.route("/api/dashboard/preview_chart", methods=["POST"])
@require_auth
def preview_chart():
    """
    POST /api/dashboard/preview_chart
    Re-renders a component in a new chart type without saving to cache.
    """
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id     = getattr(g, "user_id", None) or data.get("user_id", "default")
    db_id       = data.get("db_id", "")
    comp        = data.get("component", {})
    new_type    = data.get("type", "")
    db_type     = data.get("db_type") or "postgresql"
    schema_name = data.get("schema_name") or "public"

    if not db_id or not comp or not new_type:
        return jsonify({"success": False, "message": "db_id, component, and type are required"}), 400

    comp_copy         = dict(comp)
    comp_copy["type"] = new_type
    x_key     = comp_copy.get("x_key") or comp_copy.get("_x_key")
    y_key     = comp_copy.get("y_key") or comp_copy.get("_y_key")
    label_key = comp_copy.get("label_key") or comp_copy.get("_label_key")
    value_key = comp_copy.get("value_key") or comp_copy.get("_value_key")

    if new_type == "donut_chart":
        comp_copy["label_key"] = label_key or x_key
        comp_copy["value_key"] = value_key or y_key
    else:
        comp_copy["x_key"] = x_key or label_key
        comp_copy["y_key"] = y_key or value_key

    rendered = _execute_component(comp_copy, db_id, org_id=org_id, db_type=db_type, schema_name=schema_name)
    return jsonify({"success": True, "component": rendered}), 200


@dashboard_blueprint.route("/api/dashboard/update_component", methods=["POST"])
@require_auth
def update_dashboard_component():
    """
    POST /api/dashboard/update_component
    Updates a component's chart type permanently in the cached dashboard.
    """
    data         = request.get_json() or {}
    org_id       = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id      = getattr(g, "user_id", None)
    db_id        = data.get("db_id", "")
    component_id = data.get("component_id", "")
    new_type     = data.get("type", "")
    db_type      = data.get("db_type", "postgresql")
    schema_name  = data.get("schema_name", "public")

    if not db_id or not component_id or not new_type:
        return jsonify({"success": False, "message": "db_id, component_id, and type are required"}), 400

    cached = dashboard_store.get_dashboard(org_id, db_id, user_id=user_id)
    if not cached:
        return jsonify({"success": False, "message": "No cached dashboard found. Generate first."}), 404

    components = cached.get("components", [])
    title      = cached.get("title", "Database Dashboard")

    updated_comp = None
    for idx, comp in enumerate(components):
        if comp.get("id") == component_id:
            comp["type"] = new_type
            x_key     = comp.get("x_key") or comp.get("_x_key")
            y_key     = comp.get("y_key") or comp.get("_y_key")
            label_key = comp.get("label_key") or comp.get("_label_key")
            value_key = comp.get("value_key") or comp.get("_value_key")

            if new_type == "donut_chart":
                comp["label_key"] = label_key or x_key
                comp["value_key"] = value_key or y_key
            else:
                comp["x_key"] = x_key or label_key
                comp["y_key"] = y_key or value_key

            rendered        = _execute_component(comp, db_id, org_id=org_id, db_type=db_type, schema_name=schema_name)
            components[idx] = rendered
            updated_comp    = rendered
            break

    if not updated_comp:
        return jsonify({"success": False, "message": "Component not found"}), 404

    dashboard_store.save_dashboard(org_id, db_id, title, components, user_id=user_id)
    return jsonify({"success": True, "component": updated_comp}), 200


@dashboard_blueprint.route("/api/dashboard/save_layout", methods=["POST"])
@require_auth
def save_dashboard_layout():
    """
    POST /api/dashboard/save_layout
    Body: { db_id, components, title? }
    Saves the complete list of components (including custom widgets) to the cached store.
    """
    data        = request.get_json() or {}
    org_id      = getattr(g, "org_id", None) or data.get("org_id", "default")
    user_id     = getattr(g, "user_id", None)
    db_id       = data.get("db_id", "")
    components  = data.get("components", [])
    title       = data.get("title")

    if not db_id:
        return jsonify({"success": False, "message": "db_id is required"}), 400

    cached = dashboard_store.get_dashboard(org_id, db_id, user_id=user_id)
    if not cached:
        return jsonify({"success": False, "message": "No cached dashboard found. Generate first."}), 404

    db_title = title or cached.get("title", "Database Dashboard")
    dashboard_store.save_dashboard(org_id, db_id, db_title, components, user_id=user_id)
    return jsonify({"success": True}), 200

