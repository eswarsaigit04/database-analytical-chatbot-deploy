"""
api/routes/settings.py
======================
Organization settings routes.
"""

import traceback

from flask import Blueprint, request, jsonify, g

from utils.logger import logger
from auth.routes import require_auth
from storage.org_store import get_org_settings, update_org_settings

settings_blueprint = Blueprint("org_mgmt", __name__)


@settings_blueprint.route("/settings", methods=["GET"])
@require_auth
def get_settings():
    """
    Returns the personalization settings for the current organization.
    The org_id is read from the authenticated JWT token.
    """
    try:
        org_id = getattr(g, "org_id", None)
        if not org_id:
            return jsonify({"success": False, "message": "Unauthorized"}), 401

        settings = get_org_settings(org_id)
        return jsonify({"success": True, "org_id": org_id, "settings": settings}), 200
    except Exception as e:
        logger.error(f"get_settings error: {e}\n{traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)}), 500


@settings_blueprint.route("/settings", methods=["POST"])
@require_auth
def update_settings():
    """
    Updates personalization settings for the current organization.

    Expected JSON body (all fields optional):
    {
        "row_limit":            10,         (int|null)   Cap SELECT results at N rows
        "answer_format":        "bullets",  (str|null)   "bullets" | "paragraph" | "table"
        "custom_instructions":  "...",      (str|null)   Freeform prompt instructions
    }
    """
    try:
        org_id = getattr(g, "org_id", None)
        if not org_id:
            return jsonify({"success": False, "message": "Unauthorized"}), 401

        data = request.get_json() or {}

        # Allow only known keys
        allowed = {"row_limit", "answer_format", "custom_instructions", "rag_chunking_strategy",
                   "vector_db", "reranker_model", "embedding_model"}
        settings = {k: v for k, v in data.items() if k in allowed}

        # Basic validation
        if "row_limit" in settings and settings["row_limit"] is not None:
            try:
                settings["row_limit"] = int(settings["row_limit"])
                if settings["row_limit"] < 1:
                    settings["row_limit"] = None
            except (ValueError, TypeError):
                return jsonify({"success": False, "message": "row_limit must be an integer"}), 400

        if "answer_format" in settings and settings["answer_format"] not in (
            None, "bullets", "paragraph", "table"
        ):
            return jsonify({
                "success": False,
                "message": "answer_format must be 'bullets', 'paragraph', 'table', or null"
            }), 400

        ok = update_org_settings(org_id, settings)
        if not ok:
            return jsonify({"success": False, "message": "Failed to update settings"}), 500

        logger.info(f"update_settings: org={org_id} settings={settings}")
        return jsonify({"success": True, "org_id": org_id, "settings": settings}), 200
    except Exception as e:
        logger.error(f"update_settings error: {e}\n{traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)}), 500
