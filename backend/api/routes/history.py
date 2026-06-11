"""
api/routes/history.py
=====================
Chat conversation history CRUD routes.
"""

import traceback

from flask import Blueprint, request, jsonify, g

from utils.logger import logger
from auth.routes import require_auth
from storage.chat_store import (
    create_conversation as cs_create_conversation,
    list_conversations  as cs_list_conversations,
    get_conversation    as cs_get_conversation,
    rename_conversation as cs_rename_conversation,
    delete_conversation as cs_delete_conversation,
    list_messages       as cs_list_messages,
)

history_blueprint = Blueprint("chat_history", __name__)


@history_blueprint.route("", methods=["GET"])
@require_auth
def list_chats():
    """List all chat conversations for the authenticated user/org."""
    try:
        user_id = getattr(g, "user_id", None)
        org_id  = getattr(g, "org_id",  None)
        if not user_id or not org_id:
            return jsonify({"success": False, "message": "Unauthorized"}), 401
        convs = cs_list_conversations(org_id=org_id, user_id=user_id)
        return jsonify({"success": True, "conversations": convs}), 200
    except Exception as e:
        logger.error(f"list_chats error: {e}\n{traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)}), 500


@history_blueprint.route("", methods=["POST"])
@require_auth
def create_chat():
    """Create a new (empty) chat conversation. Body: { db_id?, title? }"""
    try:
        user_id = getattr(g, "user_id", None)
        org_id  = getattr(g, "org_id",  None)
        if not user_id or not org_id:
            return jsonify({"success": False, "message": "Unauthorized"}), 401
        d = request.get_json() or {}
        conv = cs_create_conversation(
            org_id=org_id, user_id=user_id,
            db_id=d.get("db_id"),
            title=d.get("title") or "New chat",
        )
        return jsonify({"success": True, "conversation": conv}), 201
    except Exception as e:
        logger.error(f"create_chat error: {e}\n{traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)}), 500


@history_blueprint.route("/<conversation_id>", methods=["GET"])
@require_auth
def get_chat(conversation_id):
    """Fetch a conversation and all its messages (with SQL, data, charts)."""
    try:
        user_id = getattr(g, "user_id", None)
        org_id  = getattr(g, "org_id",  None)
        if not user_id or not org_id:
            return jsonify({"success": False, "message": "Unauthorized"}), 401
        conv = cs_get_conversation(conversation_id, org_id, user_id)
        if not conv:
            return jsonify({"success": False, "message": "Conversation not found"}), 404
        msgs = cs_list_messages(conversation_id, org_id, user_id) or []
        return jsonify({"success": True, "conversation": conv, "messages": msgs}), 200
    except Exception as e:
        logger.error(f"get_chat error: {e}\n{traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)}), 500


@history_blueprint.route("/<conversation_id>", methods=["PATCH"])
@require_auth
def rename_chat(conversation_id):
    """Rename a conversation. Body: { title }"""
    try:
        user_id = getattr(g, "user_id", None)
        org_id  = getattr(g, "org_id",  None)
        if not user_id or not org_id:
            return jsonify({"success": False, "message": "Unauthorized"}), 401
        d = request.get_json() or {}
        title = (d.get("title") or "").strip()
        if not title:
            return jsonify({"success": False, "message": "title is required"}), 400
        ok = cs_rename_conversation(conversation_id, org_id, user_id, title)
        if not ok:
            return jsonify({"success": False, "message": "Conversation not found"}), 404
        return jsonify({"success": True}), 200
    except Exception as e:
        logger.error(f"rename_chat error: {e}\n{traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)}), 500


@history_blueprint.route("/<conversation_id>", methods=["DELETE"])
@require_auth
def delete_chat(conversation_id):
    """Delete a conversation (cascades messages)."""
    try:
        user_id = getattr(g, "user_id", None)
        org_id  = getattr(g, "org_id",  None)
        if not user_id or not org_id:
            return jsonify({"success": False, "message": "Unauthorized"}), 401
        ok = cs_delete_conversation(conversation_id, org_id, user_id)
        if not ok:
            return jsonify({"success": False, "message": "Conversation not found"}), 404
        return jsonify({"success": True}), 200
    except Exception as e:
        logger.error(f"delete_chat error: {e}\n{traceback.format_exc()}")
        return jsonify({"success": False, "error": str(e)}), 500
