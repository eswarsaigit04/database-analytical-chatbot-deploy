"""
api/routes/chat.py
==================
Chat query routes: blocking and SSE streaming.
Also includes schema management (sync/inspect/reset) and semantic cache endpoints.
"""

import os
import json
import queue
import threading
import traceback

from flask import Blueprint, request, jsonify, Response, stream_with_context, g

from utils.logger import logger
from core.session_memory import get_or_create_session, reset_session
from storage.chat_store import (
    create_conversation as cs_create_conversation,
    get_conversation    as cs_get_conversation,
    add_message         as cs_add_message,
    list_messages       as cs_list_messages,
)
from auth.routes import require_auth

chat_blueprint = Blueprint("ai_chat", __name__)

# These singletons are injected from main.py at startup
_orchestrator    = None
_vector_store    = None
_semantic_cache  = None


def init_chat_routes(orchestrator, vector_store, semantic_cache):
    """Called once from main.py to wire up the shared singletons."""
    global _orchestrator, _vector_store, _semantic_cache
    _orchestrator   = orchestrator
    _vector_store   = vector_store
    _semantic_cache = semantic_cache


# ---------------------------------------------------------------------------
# Route: POST /query  — Blocking chat endpoint
# ---------------------------------------------------------------------------
@chat_blueprint.route("/query", methods=["POST"])
@require_auth
def handle_chat_query():
    """
    Main chatbot entry point (blocking).

    Expected JSON body:
    {
        "query":       "How many open matters are there?",
        "user_id":     "u_123",
        "org_id":      "org_abc",
        "db_id":       "db_001",
        "db_type":     "postgresql",     (optional, default: postgresql)
        "schema_name": "legal_saas",     (optional, default: public)
        "session_id":  "sess_xyz"        (optional, auto-generated if missing)
    }
    """
    try:
        from pipeline.connection_manager import get_connection as cm_get_connection, release_connection as cm_release_connection

        data = request.get_json()
        if not data or "query" not in data:
            return jsonify({"success": False, "message": "query field is required"}), 400

        query       = data["query"].strip()
        user_id     = getattr(g, "user_id", None) or data.get("user_id", "anonymous")
        org_id      = getattr(g, "org_id",  None) or data.get("org_id",  "default")
        db_id       = data.get("db_id", "default")
        db_type     = data.get("db_type", "postgresql")
        schema_name = data.get("schema_name", "public")
        session_id  = data.get("session_id") or f"sess_{os.urandom(6).hex()}"
        conversation_id = data.get("conversation_id")

        # --- Chat persistence: ensure a conversation exists ---
        conv = None
        if conversation_id:
            try:
                conv = cs_get_conversation(conversation_id, org_id, user_id)
            except Exception as e:
                logger.warning(f"chat_store.get_conversation failed: {e}")
                conv = None
        if conv is None:
            title = (query[:60] + "…") if len(query) > 60 else query
            try:
                conv = cs_create_conversation(
                    org_id=org_id, user_id=user_id, db_id=db_id, title=title or "New chat"
                )
                conversation_id = conv["conversation_id"]
            except Exception as e:
                logger.error(f"chat_store.create_conversation failed: {e}")
                conversation_id = None

        # --- Hydrate conversation history into session memory ---
        # Always evict any stale in-memory session so history is reloaded fresh from DB.
        reset_session(session_id)
        mem = get_or_create_session(
            session_id=session_id, user_id=user_id, org_id=org_id,
            db_id=db_id, db_type=db_type, schema_name=schema_name
        )
        if not mem.conversation_history and conversation_id:
            try:
                past_msgs = cs_list_messages(conversation_id, org_id, user_id)
                if past_msgs:
                    for msg in past_msgs:
                        if msg["role"] in ("user", "assistant"):
                            mem.conversation_history.append({"role": msg["role"], "content": msg.get("content", "")})
            except Exception as e:
                logger.warning(f"Failed to hydrate history for conv {conversation_id}: {e}")

        if conversation_id:
            try:
                cs_add_message(conversation_id=conversation_id, role="user", content=query)
            except Exception as e:
                logger.warning(f"chat_store.add_message (user) failed: {e}")

        logger.info(
            f"Query received | session={session_id} | conv={conversation_id} | "
            f"org={org_id} | db={db_id} | query='{query[:80]}'"
        )

        def get_conn():
            return cm_get_connection(db_id)

        def release_conn(conn):
            cm_release_connection(db_id, conn)

        result = _orchestrator.handle(
            query=query,
            user_id=user_id,
            org_id=org_id,
            db_id=db_id,
            db_type=db_type,
            schema_name=schema_name,
            session_id=session_id,
            get_conn=get_conn,
            release_conn=release_conn,
        )

        if conversation_id:
            try:
                saved_msg = cs_add_message(
                    conversation_id=conversation_id,
                    role="assistant",
                    content=result.get("answer") or "",
                    sql=result.get("sql"),
                    query_type=result.get("query_type"),
                    understanding=result.get("understanding"),
                    data=result.get("data"),
                    charts=result.get("visualizations"),
                    is_error=bool(result.get("is_error")),
                )
                if (
                    saved_msg
                    and not result.get("cache_hit")
                    and not result.get("is_error")
                    and result.get("query_type") not in ("ERROR", "GREET", "NO_SCHEMA")
                ):
                    try:
                        _semantic_cache.store(
                            query=query,
                            message_id=saved_msg["message_id"],
                            org_id=org_id,
                            db_id=db_id,
                            query_type=result.get("query_type", ""),
                        )
                    except Exception as _ce:
                        logger.warning(f"semantic_cache.store failed (non-fatal): {_ce}")
            except Exception as e:
                logger.warning(f"chat_store.add_message (assistant) failed: {e}")

        # Notify user that a meaningful query completed
        if (
            conversation_id
            and not result.get("is_error")
            and result.get("query_type") not in ("ERROR", "GREET", "NO_SCHEMA")
        ):
            try:
                from api.routes.notifications.store import create_notification
                _words = query.split()
                prompt_preview = (" ".join(_words[:5]) + "…") if len(_words) > 5 else query
                create_notification(
                    org_id=org_id,
                    user_id=user_id,
                    type="chat_completed",
                    message=f'Query completed: "{prompt_preview}"',
                    metadata={"conversation_id": conversation_id, "db_id": db_id},
                )
            except Exception as _ne:
                logger.warning(f"chat notification (blocking) failed (non-fatal): {_ne}")

        logger.info(
            f"Query complete | session={session_id} | conv={conversation_id} | "
            f"type={result.get('query_type')}"
        )
        return jsonify({
            "success": True,
            "conversation_id": conversation_id,
            **result,
        }), 200

    except Exception as e:
        logger.error(f"handle_chat_query: Unhandled error — {e}")
        logger.error(traceback.format_exc())
        return jsonify({
            "success": False,
            "message": "An unexpected error occurred.",
            "error": str(e)
        }), 500


# ---------------------------------------------------------------------------
# Route: POST /query/stream  — SSE streaming variant
# ---------------------------------------------------------------------------
@chat_blueprint.route("/query/stream", methods=["POST"])
@require_auth
def handle_chat_query_stream():
    """
    Server-Sent Events variant of /query. Streams progress events as the
    orchestrator walks the pipeline, then streams a final result event.

    Event format (SSE `data:` line contains JSON):
        {"type": "progress", "step": "classify", "label": "...", "status": "start"|"done"|"retry", ...}
        {"type": "final",    "result": { ...same payload as /query... }}
        {"type": "error",    "message": "..."}
    """
    from pipeline.connection_manager import get_connection as cm_get_connection, release_connection as cm_release_connection

    data = request.get_json() or {}
    if "query" not in data:
        return jsonify({"success": False, "message": "query field is required"}), 400

    query       = data["query"].strip()
    user_id     = getattr(g, "user_id", None) or data.get("user_id", "anonymous")
    org_id      = getattr(g, "org_id",  None) or data.get("org_id",  "default")
    db_id       = data.get("db_id", "default")
    db_type     = data.get("db_type", "postgresql")
    schema_name = data.get("schema_name", "public")
    session_id  = data.get("session_id") or f"sess_{os.urandom(6).hex()}"
    conversation_id = data.get("conversation_id")

    # --- Chat persistence: ensure a conversation exists ---
    conv = None
    if conversation_id:
        try:
            conv = cs_get_conversation(conversation_id, org_id, user_id)
        except Exception as e:
            logger.warning(f"chat_store.get_conversation failed: {e}")
            conv = None
    if conv is None:
        title = (query[:60] + "…") if len(query) > 60 else query
        try:
            conv = cs_create_conversation(
                org_id=org_id, user_id=user_id, db_id=db_id, title=title or "New chat"
            )
            conversation_id = conv["conversation_id"]
        except Exception as e:
            logger.error(f"chat_store.create_conversation failed: {e}")
            conversation_id = None

    # --- Hydrate conversation history ---
    # Always evict any stale in-memory session so history is reloaded fresh from DB.
    reset_session(session_id)
    mem = get_or_create_session(
        session_id=session_id, user_id=user_id, org_id=org_id,
        db_id=db_id, db_type=db_type, schema_name=schema_name
    )
    if not mem.conversation_history and conversation_id:
        try:
            past_msgs = cs_list_messages(conversation_id, org_id, user_id)
            if past_msgs:
                for msg in past_msgs:
                    if msg["role"] in ("user", "assistant"):
                        mem.conversation_history.append({"role": msg["role"], "content": msg.get("content", "")})
        except Exception as e:
            logger.warning(f"Failed to hydrate history for conv {conversation_id}: {e}")

    if conversation_id:
        try:
            cs_add_message(conversation_id=conversation_id, role="user", content=query)
        except Exception as e:
            logger.warning(f"chat_store.add_message (user) failed: {e}")

    logger.info(
        f"Stream query | session={session_id} | conv={conversation_id} | "
        f"org={org_id} | db={db_id} | query='{query[:80]}'"
    )

    event_q: "queue.Queue[dict]" = queue.Queue()
    SENTINEL = {"__sentinel__": True}

    def _run_pipeline():
        try:
            def get_conn():
                return cm_get_connection(db_id)

            def release_conn(conn):
                cm_release_connection(db_id, conn)

            def on_progress(evt: dict):
                event_q.put({"type": "progress", **evt})

            result = _orchestrator.handle(
                query=query,
                user_id=user_id,
                org_id=org_id,
                db_id=db_id,
                db_type=db_type,
                schema_name=schema_name,
                session_id=session_id,
                get_conn=get_conn,
                release_conn=release_conn,
                on_progress=on_progress,
            )

            if conversation_id:
                try:
                    saved_msg = cs_add_message(
                        conversation_id=conversation_id,
                        role="assistant",
                        content=result.get("answer") or "",
                        sql=result.get("sql"),
                        query_type=result.get("query_type"),
                        understanding=result.get("understanding"),
                        data=result.get("data"),
                        charts=result.get("visualizations"),
                        is_error=bool(result.get("is_error")),
                    )
                    if (
                        saved_msg
                        and not result.get("cache_hit")
                        and not result.get("is_error")
                        and result.get("query_type") not in ("ERROR", "GREET", "NO_SCHEMA")
                    ):
                        try:
                            _semantic_cache.store(
                                query=query,
                                message_id=saved_msg["message_id"],
                                org_id=org_id,
                                db_id=db_id,
                                query_type=result.get("query_type", ""),
                            )
                        except Exception as _ce:
                            logger.warning(f"semantic_cache.store failed (non-fatal): {_ce}")
                except Exception as e:
                    logger.warning(f"chat_store.add_message (assistant) failed: {e}")

            # Notify user that a meaningful query completed
            if (
                conversation_id
                and not result.get("is_error")
                and result.get("query_type") not in ("ERROR", "GREET", "NO_SCHEMA")
            ):
                try:
                    from api.routes.notifications.store import create_notification
                    _words = query.split()
                    prompt_preview = (" ".join(_words[:5]) + "…") if len(_words) > 5 else query
                    create_notification(
                        org_id=org_id,
                        user_id=user_id,
                        type="chat_completed",
                        message=f'Query completed: "{prompt_preview}"',
                        metadata={"conversation_id": conversation_id, "db_id": db_id},
                    )
                except Exception as _ne:
                    logger.warning(f"chat notification (stream) failed (non-fatal): {_ne}")

            event_q.put({
                "type": "final",
                "result": {
                    "success": True,
                    "conversation_id": conversation_id,
                    **result,
                },
            })
        except Exception as e:
            logger.error(f"handle_chat_query_stream worker error: {e}")
            logger.error(traceback.format_exc())
            event_q.put({"type": "error", "message": str(e)})
        finally:
            event_q.put(SENTINEL)

    worker = threading.Thread(target=_run_pipeline, daemon=True)
    worker.start()

    def _sse_format(payload: dict) -> str:
        return f"data: {json.dumps(payload, default=str)}\n\n"

    @stream_with_context
    def _generator():
        yield _sse_format({"type": "open"})
        while True:
            try:
                evt = event_q.get(timeout=30)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if evt is SENTINEL:
                yield _sse_format({"type": "done"})
                break
            yield _sse_format(evt)

    headers = {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    }
    return Response(_generator(), headers=headers)


# ---------------------------------------------------------------------------
# Route: POST /sync-schema
# ---------------------------------------------------------------------------
@chat_blueprint.route("/sync-schema", methods=["POST"])
@require_auth
def sync_schema():
    try:
        data = request.get_json() or {}
        org_id = data.get("org_id", "default")
        db_id  = data.get("db_id", "default")

        schema_path = os.path.join(
            os.path.dirname(__file__), "..", "..", "table_metadata_descriptions.json"
        )
        if not os.path.exists(schema_path):
            return jsonify({
                "success": False,
                "message": f"Metadata file not found at {schema_path}"
            }), 404

        with open(schema_path, "r", encoding="utf-8") as f:
            docs = json.load(f)

        logger.info(f"sync-schema: Indexing {len(docs)} tables for org={org_id}, db={db_id}")
        _vector_store.index_schemas(docs, org_id=org_id, db_id=db_id)

        return jsonify({
            "success": True,
            "message": f"Successfully indexed {len(docs)} tables.",
            "org_id": org_id,
            "db_id": db_id
        }), 200

    except Exception as e:
        logger.error(f"sync-schema error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------------------------------------------------------------------
# Route: GET /inspect-schema
# ---------------------------------------------------------------------------
@chat_blueprint.route("/inspect-schema", methods=["GET"])
@require_auth
def inspect_schema():
    try:
        org_id = request.args.get("org_id") or "default"
        db_id  = request.args.get("db_id") or "default"
        limit  = int(request.args.get("limit", 100))  # Default: first 100 tables
        offset = int(request.args.get("offset", 0))
        include_details = request.args.get("include_details", "false").lower() == "true"

        logger.info(f"inspect-schema: org_id={org_id}, db_id={db_id}, limit={limit}, offset={offset}")

        data = _vector_store.get_all_indexed_tables(
            org_id=org_id, db_id=db_id,
            limit=limit, offset=offset
        )
        metadatas = data.get("metadatas", [])

        refined_tables = []
        for meta in metadatas:
            table_entry = {
                "table_name": meta.get("table_name"),
                "org_id": meta.get("org_id"),
                "db_id": meta.get("db_id"),
            }

            # Only parse JSON if explicitly requested (slower path)
            if include_details:
                try:
                    table_entry["table_details"] = json.loads(meta.get("json_data", "{}"))
                except Exception:
                    table_entry["table_details"] = {}

            refined_tables.append(table_entry)

        return jsonify({
            "success": True,
            "org_id": org_id,
            "db_id": db_id,
            "count": len(refined_tables),
            "total_available": len(metadatas),  # May exceed limit if more tables exist
            "limit": limit,
            "offset": offset,
            "tables": refined_tables
        }), 200

    except Exception as e:
        logger.error(f"inspect-schema error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------------------------------------------------------------------
# Route: POST /reset-schema
# ---------------------------------------------------------------------------
@chat_blueprint.route("/reset-schema", methods=["POST"])
@require_auth
def reset_schema():
    try:
        data = request.get_json() or {}
        org_id = data.get("org_id", "default")
        db_id  = data.get("db_id", "default")

        logger.info(f"reset-schema: Deleting entries for org={org_id}, db={db_id}")
        _vector_store.delete_by_org_db(org_id=org_id, db_id=str(db_id))

        schema_path = os.path.join(
            os.path.dirname(__file__), "..", "..", "table_metadata_descriptions.json"
        )
        if not os.path.exists(schema_path):
            return jsonify({
                "success": False,
                "message": "Metadata file not found. Cannot rebuild."
            }), 404

        with open(schema_path, "r", encoding="utf-8") as f:
            docs = json.load(f)

        _vector_store.index_schemas(docs, org_id=org_id, db_id=db_id)
        logger.info(f"reset-schema: Rebuilt index with {len(docs)} tables.")

        return jsonify({
            "success": True,
            "message": f"Reset and rebuilt index with {len(docs)} tables.",
            "org_id": org_id,
            "db_id": db_id
        }), 200

    except Exception as e:
        logger.error(f"reset-schema error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------------------------------------------------------------------
# Route: POST /cache/invalidate
# ---------------------------------------------------------------------------
@chat_blueprint.route("/cache/invalidate", methods=["POST"])
@require_auth
def cache_invalidate():
    try:
        d = request.get_json() or {}
        org_id = getattr(g, "org_id", None) or d.get("org_id", "default")
        db_id  = d.get("db_id", "default")

        deleted = _semantic_cache.invalidate(org_id=org_id, db_id=db_id)
        logger.info(f"cache/invalidate: org={org_id} db={db_id} deleted={deleted}")
        return jsonify({
            "success": True,
            "org_id":  org_id,
            "db_id":   db_id,
            "deleted_entries": deleted,
        }), 200
    except Exception as e:
        logger.error(f"cache/invalidate error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------------------------------------------------------------------
# Route: GET /cache/stats
# ---------------------------------------------------------------------------
@chat_blueprint.route("/cache/stats", methods=["GET"])
@require_auth
def cache_stats():
    try:
        org_id = getattr(g, "org_id", None) or request.args.get("org_id") or "default"
        db_id  = request.args.get("db_id") or "default"

        stats = _semantic_cache.get_stats(org_id=org_id, db_id=db_id)
        return jsonify({"success": True, "org_id": org_id, "db_id": db_id, **stats}), 200
    except Exception as e:
        logger.error(f"cache/stats error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500
