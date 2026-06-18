"""
review_routes.py
=================
Flask route handlers for the KPI review workflow.

Endpoints:
  GET  /api/dashboard/review          — load review status + all KPI decisions
  POST /api/dashboard/review/kpi      — accept or reject one KPI (with comment)
  POST /api/dashboard/review/confirm  — confirm the dashboard as reviewed
  DELETE /api/dashboard/review/kpi/<component_id> — restore (un-reject) a KPI
"""

from flask import g, jsonify, request

from auth.routes import require_auth
from utils.logger import logger

from . import dashboard_blueprint
from . import review_store


# ── GET /api/dashboard/review ─────────────────────────────────────────────────

@dashboard_blueprint.route("/api/dashboard/review", methods=["GET"])
@require_auth
def get_review_status():
    """
    Load the full review state for a user+db:
      - dashboard review status (review_pending | confirmed)
      - all KPI review decisions (accepted / rejected)
    """
    org_id  = g.org_id
    db_id   = request.args.get("db_id", "").strip()
    user_id = g.user_id

    if not db_id:
        return jsonify({"success": False, "error": "db_id is required"}), 400
    if not user_id:
        return jsonify({"success": False, "error": "user_id is required"}), 400

    try:
        # Single pooled connection for both queries — halves connection pressure
        # on this frequently-polled endpoint.
        dashboard_review, kpi_reviews = review_store.get_review_state(org_id, db_id, user_id)

        # Build a fast component_id → review dict for the frontend
        reviews_by_id = {r["component_id"]: r for r in kpi_reviews}

        return jsonify({
            "success":          True,
            "dashboard_status": dashboard_review["status"],
            "confirmed_at":     dashboard_review.get("confirmed_at"),
            "kpi_reviews":      reviews_by_id,
        })
    except Exception as e:
        logger.error(f"review_routes.get_review_status failed — {e}")
        return jsonify({"success": False, "error": str(e)}), 500


# ── POST /api/dashboard/review/kpi ───────────────────────────────────────────

@dashboard_blueprint.route("/api/dashboard/review/kpi", methods=["POST"])
@require_auth
def review_kpi():
    """
    Accept or reject a single KPI component (with optional comment).

    Body:
      db_id          : str  (required)
      component_id   : str  (required)
      component_title: str  (required)
      status         : "accepted" | "rejected"  (required)
      comment        : str  (optional)
    """
    org_id  = g.org_id
    user_id = g.user_id
    data    = request.get_json(silent=True) or {}

    db_id           = (data.get("db_id") or "").strip()
    component_id    = (data.get("component_id") or "").strip()
    component_title = (data.get("component_title") or "").strip()
    status          = (data.get("status") or "").strip()
    comment         = (data.get("comment") or "").strip() or None

    if not db_id:
        return jsonify({"success": False, "error": "db_id is required"}), 400
    if not component_id:
        return jsonify({"success": False, "error": "component_id is required"}), 400
    if status not in ("accepted", "rejected"):
        return jsonify({"success": False, "error": "status must be 'accepted' or 'rejected'"}), 400
    if not user_id:
        return jsonify({"success": False, "error": "user_id is required"}), 400

    ok = review_store.upsert_kpi_review(
        org_id, db_id, user_id, component_id, component_title, status, comment
    )
    if not ok:
        return jsonify({"success": False, "error": "Failed to save review"}), 500

    return jsonify({"success": True, "component_id": component_id, "status": status})


# ── POST /api/dashboard/review/confirm ───────────────────────────────────────

@dashboard_blueprint.route("/api/dashboard/review/confirm", methods=["POST"])
@require_auth
def confirm_review():
    """
    Mark the dashboard as confirmed (review complete) for this user.

    Body:
      db_id: str (required)
    """
    org_id  = g.org_id
    user_id = g.user_id
    data    = request.get_json(silent=True) or {}
    db_id   = (data.get("db_id") or "").strip()

    if not db_id:
        return jsonify({"success": False, "error": "db_id is required"}), 400
    if not user_id:
        return jsonify({"success": False, "error": "user_id is required"}), 400

    ok = review_store.confirm_dashboard_review(org_id, db_id, user_id)
    if not ok:
        return jsonify({"success": False, "error": "Failed to confirm review"}), 500

    return jsonify({"success": True, "dashboard_status": "confirmed"})


# ── DELETE /api/dashboard/review/kpi/<component_id> ──────────────────────────

@dashboard_blueprint.route("/api/dashboard/review/kpi/<component_id>", methods=["DELETE"])
@require_auth
def restore_kpi(component_id: str):
    """
    Restore a rejected KPI — removes the review decision entirely.

    Query params:
      db_id: str (required)
    """
    org_id  = g.org_id
    user_id = g.user_id
    db_id   = request.args.get("db_id", "").strip()

    if not db_id:
        return jsonify({"success": False, "error": "db_id is required"}), 400
    if not component_id:
        return jsonify({"success": False, "error": "component_id is required"}), 400
    if not user_id:
        return jsonify({"success": False, "error": "user_id is required"}), 400

    ok = review_store.restore_kpi_review(org_id, db_id, user_id, component_id)
    if not ok:
        return jsonify({"success": False, "error": "Failed to restore KPI"}), 500

    return jsonify({"success": True, "component_id": component_id})
