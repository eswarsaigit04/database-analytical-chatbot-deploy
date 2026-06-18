"""
notifications/routes.py
=======================
REST endpoints for the user notification system.

  GET    /api/notifications         — fetch latest 50
  PATCH  /api/notifications/:id/read — mark single as read
  DELETE /api/notifications          — clear all permanently
"""

from flask import Blueprint, jsonify, g

from auth.routes import require_auth
from utils.logger import logger
from api.routes.notifications.store import (
    list_notifications,
    mark_notification_read,
    clear_all_notifications,
)

notifications_blueprint = Blueprint("notifications", __name__)


@notifications_blueprint.route("/api/notifications", methods=["GET"])
@require_auth
def get_notifications():
    user_id = getattr(g, "user_id", None)
    org_id  = getattr(g, "org_id",  None)
    if not user_id or not org_id:
        return jsonify({"success": False, "message": "Unauthorized"}), 401

    notifications = list_notifications(org_id=org_id, user_id=user_id)
    return jsonify({"success": True, "notifications": notifications}), 200


@notifications_blueprint.route("/api/notifications/<int:notification_id>/read", methods=["PATCH"])
@require_auth
def mark_read(notification_id: int):
    user_id = getattr(g, "user_id", None)
    org_id  = getattr(g, "org_id",  None)
    if not user_id or not org_id:
        return jsonify({"success": False, "message": "Unauthorized"}), 401

    ok = mark_notification_read(
        notification_id=notification_id,
        org_id=org_id,
        user_id=user_id,
    )
    if ok:
        return jsonify({"success": True}), 200
    return jsonify({"success": False, "message": "Failed to mark as read"}), 500


@notifications_blueprint.route("/api/notifications", methods=["DELETE"])
@require_auth
def clear_notifications():
    user_id = getattr(g, "user_id", None)
    org_id  = getattr(g, "org_id",  None)
    if not user_id or not org_id:
        return jsonify({"success": False, "message": "Unauthorized"}), 401

    ok = clear_all_notifications(org_id=org_id, user_id=user_id)
    if ok:
        return jsonify({"success": True}), 200
    return jsonify({"success": False, "message": "Failed to clear notifications"}), 500
