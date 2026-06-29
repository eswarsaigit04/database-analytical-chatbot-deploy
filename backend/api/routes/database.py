"""
api/routes/database.py
======================
Database management routes: register, list, sync, reset, test-connection.
"""

import os
import threading
import traceback

from flask import Blueprint, request, jsonify, g

from utils.logger import logger
from auth.routes import require_auth
from pipeline.connection_manager import (
    register_db as cm_register_db,
    test_connection as cm_test_connection,
)
from pipeline.db_registry import DBRegistry
from pipeline.metadata_pipeline import MetadataPipeline, get_sync_status
from pipeline.discovery import fetch_available_schemas_direct

db_blueprint = Blueprint("db_mgmt", __name__)
db_registry  = DBRegistry()

# Injected from app.py — same singletons used by all routes
_vector_store    = None
_semantic_cache  = None


def init_db_routes(vector_store, semantic_cache) -> None:
    """Wire shared singletons into this blueprint at startup."""
    global _vector_store, _semantic_cache
    _vector_store   = vector_store
    _semantic_cache = semantic_cache

    from api.routes.database_upload import init_upload_routes
    init_upload_routes(db_blueprint, db_registry)


@db_blueprint.route("/test-connection", methods=["POST"])
@require_auth
def test_connection():
    """
    Test DB credentials without saving them.
    Body: { db_type, host, port, database_name, schema_name, username, password, ssl_mode }
    """
    try:
        d = request.get_json() or {}
        required = ["db_type", "host", "port", "database_name", "username", "password"]
        missing = [k for k in required if not d.get(k)]
        if missing:
            return jsonify({"success": False, "message": f"Missing fields: {missing}"}), 400

        ok, err = cm_test_connection(
            db_type=d["db_type"],
            host=d["host"],
            port=int(d["port"]),
            database=d["database_name"],
            schema_name=d.get("schema_name", "public"),
            username=d["username"],
            password=d["password"],
            ssl_mode=d.get("ssl_mode", True),
        )
        if ok:
            return jsonify({"success": True, "message": "Connection successful."}), 200
        return jsonify({"success": False, "error": err}), 400
    except Exception as e:
        logger.error(f"test-connection error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/get-schemas", methods=["POST"])
@require_auth
def get_schemas():
    """
    Returns the list of schema names available in the target database.
    Call AFTER a successful test-connection and BEFORE /register.

    Body: { db_type, host, port, database_name, username, password, ssl_mode }
    Returns: { "success": true, "schemas": ["public", "legal_saas", "hr"] }
    """
    try:
        d = request.get_json() or {}
        required = ["db_type", "host", "port", "database_name", "username", "password"]
        missing = [k for k in required if not d.get(k)]
        if missing:
            return jsonify({"success": False, "message": f"Missing fields: {missing}"}), 400

        result = fetch_available_schemas_direct({
            "db_type":       d["db_type"],
            "host":          d["host"],
            "port":          int(d["port"]),
            "database_name": d["database_name"],
            "username":      d["username"],
            "password":      d["password"],
            "ssl_mode":      d.get("ssl_mode", True),
        })
        return jsonify({
            "success":  True,
            "schemas":  result["schemas"],
            "provider": result["provider"],
        }), 200

    except Exception as e:
        logger.error(f"get-schemas error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/register", methods=["POST"])
@require_auth
def register_database():
    """
    Register a new database and trigger the metadata pipeline.
    Body: { org_id, display_name, db_type, host, port, database_name,
            schema_name, username, password, ssl_mode }
    Returns: { db_id, status: "syncing" }
    """
    try:
        d = request.get_json() or {}
        required = ["org_id", "display_name", "db_type", "host", "port",
                    "database_name", "username", "password"]
        missing = [k for k in required if not d.get(k)]
        if missing:
            return jsonify({"success": False, "message": f"Missing fields: {missing}"}), 400

        schema_name = d.get("schema_name", "public")
        db_type     = d["db_type"]
        org_id      = d["org_id"]
        user_id     = getattr(g, "user_id", "")

        # 1. Reject duplicate display names for this user+org (case-insensitive)
        if db_registry.display_name_exists(org_id, user_id, d["display_name"]):
            return jsonify({
                "success": False,
                "error": f"A connection named \"{d['display_name']}\" already exists. Please choose a different name."
            }), 400

        # 2. Quick connection test before saving anything (avoids saving broken creds)
        ok, err = cm_test_connection(
            db_type=db_type,
            host=d["host"],
            port=int(d["port"]),
            database=d["database_name"],
            schema_name=schema_name,
            username=d["username"],
            password=d["password"],
            ssl_mode=d.get("ssl_mode", True),
        )
        if not ok:
            return jsonify({"success": False, "error": f"Cannot connect: {err}"}), 400

        # 2. Save to registry
        config = {
            "org_id":        org_id,
            "user_id":       user_id,
            "display_name":  d["display_name"],
            "db_type":       db_type,
            "host":          d["host"],
            "port":          int(d["port"]),
            "database_name": d["database_name"],
            "schema_name":   schema_name,
            "username":      d["username"],
            "password":      d["password"],
            "ssl_mode":      d.get("ssl_mode", True),
            "provider":      d.get("provider", "Self-hosted"),
        }
        db_id = db_registry.register_db(config)

        # 3. Register in connection manager pool
        cm_register_db(
            db_id=db_id,
            db_type=db_type,
            host=d["host"],
            port=int(d["port"]),
            database=d["database_name"],
            schema_name=schema_name,
            username=d["username"],
            password=d["password"],
            ssl_mode=d.get("ssl_mode", True),
            org_id=org_id,
        )

        # 4. Kick off pipeline in background thread
        pipeline = MetadataPipeline()
        t = threading.Thread(
            target=pipeline.run,
            kwargs=dict(db_id=db_id, org_id=org_id,
                        db_type=db_type, schema_name=schema_name,
                        user_id=getattr(g, "user_id", "")),
            daemon=True,
        )
        t.start()

        logger.info(f"register: db_id='{db_id}' registered, pipeline started.")
        return jsonify({"success": True, "db_id": db_id, "status": "syncing"}), 201

    except Exception as e:
        logger.error(f"register error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/list", methods=["GET"])
@require_auth
def list_databases():
    """List all registered databases for an org. Query param: ?org_id="""
    import time as _time
    t0 = _time.perf_counter()
    try:
        org_id  = getattr(g, "org_id", None) or request.args.get("org_id")
        user_id = getattr(g, "user_id", "") or ""
        t_auth = _time.perf_counter()
        logger.info(f"[list-databases] t_auth={t_auth - t0:.3f}s org_id={org_id} user_id={user_id}")

        if not org_id:
            return jsonify({"success": False, "message": "org_id is required"}), 400

        dbs = db_registry.list_databases(org_id, user_id=user_id)
        t_query = _time.perf_counter()
        logger.info(f"[list-databases] t_query={t_query - t_auth:.3f}s rows={len(dbs)}")

        result = []
        for db in dbs:
            db_type = db.get("db_type") or ""
            schema_name = db.get("schema_name") or ""
            
            if schema_name and schema_name.startswith("upl_"):
                mapped_type = "CSV/EXCEL Files"
            else:
                type_lower = db_type.lower()
                if type_lower == "postgresql":
                    mapped_type = "PostgreSQL"
                elif type_lower == "mysql":
                    mapped_type = "MySQL"
                elif type_lower == "sqlite":
                    mapped_type = "SQLite"
                elif type_lower == "oracledb":
                    mapped_type = "Oracle Database"
                else:
                    mapped_type = db_type.title() if db_type else ""
            
            result.append({
                **db,
                "db_id": str(db["db_id"]),
                "db_type": mapped_type,
                "sync_status": db.get("status"),
                "is_default": bool(db.get("is_default", False)),
                "last_synced_at": str(db["last_synced_at"]) if db.get("last_synced_at") else None,
                "created_at": str(db["created_at"]) if db.get("created_at") else None
            })
            
        t_total = _time.perf_counter()
        logger.info(f"[list-databases] t_serialize={t_total - t_query:.3f}s t_total={t_total - t0:.3f}s")

        return jsonify({"success": True, "databases": result}), 200
    except Exception as e:
        logger.error(f"list-databases error after {_time.perf_counter() - t0:.3f}s: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/sync-status", methods=["GET"])
@require_auth
def sync_status():
    """Poll pipeline status for a db_id. Query param: ?db_id="""
    db_id = request.args.get("db_id")
    if not db_id:
        return jsonify({"success": False, "message": "db_id is required"}), 400
    return jsonify({"success": True, **get_sync_status(db_id)}), 200


@db_blueprint.route("/sync", methods=["POST"])
@require_auth
def smart_sync():
    """
    Smart sync: diff live schema vs. indexed schema and re-index only changes.
    Body: { db_id, org_id }
    """
    try:
        d = request.get_json() or {}
        db_id  = d.get("db_id")
        org_id = d.get("org_id")
        if not db_id or not org_id:
            return jsonify({"success": False, "message": "db_id and org_id are required"}), 400

        cfg = db_registry.get_db_config(str(db_id))
        if not cfg:
            return jsonify({"success": False, "message": "db_id not found"}), 404

        db_type     = cfg["db_type"]
        schema_name = cfg.get("schema_name", "public")

        # Ensure pool is registered
        try:
            from pipeline.connection_manager import get_db_config as cm_cfg
            cm_cfg(str(db_id))
        except KeyError:
            cm_register_db(
                db_id=str(db_id), db_type=db_type,
                host=cfg["host"], port=cfg["port"],
                database=cfg["database_name"], schema_name=schema_name,
                username=cfg["username"], password=cfg["password"],
                ssl_mode=cfg.get("ssl_mode", True), org_id=org_id,
            )

        # Invalidate the rendered dashboard cache — data may have changed.
        # The LLM SQL plan is kept (schema structure unchanged for a smart sync).
        try:
            from storage.dashboard_store import delete_dashboard
            _user_id = getattr(g, "user_id", None)
            delete_dashboard(org_id=org_id, db_id=str(db_id), user_id=_user_id)
            logger.info(f"smart-sync: invalidated dashboard cache for db_id='{db_id}' user={_user_id}")
        except Exception as _de:
            logger.warning(f"smart-sync: dashboard cache invalidation failed (non-fatal): {_de}")

        pipeline = MetadataPipeline()
        t = threading.Thread(
            target=pipeline.smart_sync,
            kwargs=dict(db_id=str(db_id), org_id=org_id,
                        db_type=db_type, schema_name=schema_name,
                        user_id=getattr(g, "user_id", "")),
            daemon=True,
        )
        t.start()

        return jsonify({"success": True, "db_id": str(db_id), "status": "syncing"}), 200
    except Exception as e:
        logger.error(f"smart-sync error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/reset", methods=["POST"])
@require_auth
def reset_database():
    """
    Full reset: wipe ALL stale data for this org+db, then run the full pipeline.
    Clears: vector store, semantic cache, dashboard cache, schema_data JSON file.
    Body: { db_id, org_id }
    """
    import os
    from storage.dashboard_store import delete_dashboard, delete_llm_config

    try:
        d = request.get_json() or {}
        db_id  = d.get("db_id")
        org_id = getattr(g, "org_id", None) or d.get("org_id")
        if not db_id or not org_id:
            return jsonify({"success": False, "message": "db_id and org_id are required"}), 400

        cfg = db_registry.get_db_config(str(db_id))
        if not cfg:
            return jsonify({"success": False, "message": "db_id not found"}), 404

        db_type     = cfg["db_type"]
        schema_name = cfg.get("schema_name", "public")

        # 1. Wipe vector store entries (use injected singleton for consistency)
        vs = _vector_store
        if vs is None:
            from services.vector_store import VectorStore
            vs = VectorStore()
        logger.info(f"reset: Deleting vector entries for db_id='{db_id}'")
        vs.delete_by_org_db(org_id=org_id, db_id=str(db_id))

        # 2. Invalidate semantic cache so old answers are not returned
        sc = _semantic_cache
        if sc is None:
            from services.semantic_cache import SemanticCache
            sc = SemanticCache()
        try:
            deleted = sc.invalidate(org_id=org_id, db_id=str(db_id))
            logger.info(f"reset: Invalidated {deleted} semantic cache entries for db_id='{db_id}'")
        except Exception as _ce:
            logger.warning(f"reset: semantic cache invalidation failed (non-fatal): {_ce}")

        # 3. Delete all cached dashboard data — rendered cache AND LLM SQL plan,
        #    since a full reset implies the schema may have changed.
        try:
            _user_id = getattr(g, "user_id", None)
            delete_dashboard(org_id=org_id, db_id=str(db_id), user_id=_user_id)
            delete_llm_config(org_id=org_id, db_id=str(db_id), user_id=_user_id)
            logger.info(f"reset: Deleted dashboard cache and LLM plan for db_id='{db_id}' user={_user_id}")
        except Exception as _de:
            logger.warning(f"reset: dashboard cache delete failed (non-fatal): {_de}")

        # 4. Delete schema_data progress file so descriptions are fully regenerated
        try:
            _here = os.path.dirname(os.path.abspath(__file__))
            schema_file = os.path.normpath(
                os.path.join(_here, "..", "..", "pipeline", "schema_data", org_id, f"{db_id}_desc.json")
            )
            if os.path.exists(schema_file):
                os.remove(schema_file)
                logger.info(f"reset: Deleted schema_data file: {schema_file}")
        except Exception as _fe:
            logger.warning(f"reset: schema_data file deletion failed (non-fatal): {_fe}")

        # 5. Ensure connection pool is registered
        try:
            from pipeline.connection_manager import get_db_config as cm_cfg
            cm_cfg(str(db_id))
        except KeyError:
            cm_register_db(
                db_id=str(db_id), db_type=db_type,
                host=cfg["host"], port=cfg["port"],
                database=cfg["database_name"], schema_name=schema_name,
                username=cfg["username"], password=cfg["password"],
                ssl_mode=cfg.get("ssl_mode", True), org_id=org_id,
            )

        # 6. Run full pipeline in background
        pipeline = MetadataPipeline()
        t = threading.Thread(
            target=pipeline.run,
            kwargs=dict(db_id=str(db_id), org_id=org_id,
                        db_type=db_type, schema_name=schema_name,
                        user_id=getattr(g, "user_id", "")),
            daemon=True,
        )
        t.start()

        return jsonify({"success": True, "db_id": str(db_id), "status": "syncing",
                        "message": "All stale data cleared, full rebuild started."}), 200
    except Exception as e:
        logger.error(f"reset error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/delete", methods=["POST"])
@require_auth
def delete_database():
    """
    Remove a database connection from the portal and wipe all associated system data.
    The user's actual database is never touched.

    Cleans up: registry record, vector store, semantic cache, all dashboard data
    (rendered cache + LLM plans + telemetry), chat conversations + messages,
    schema_data file, dashboard_scripts folder, and connection pool entry.
    Body: { db_id, org_id }
    """
    import os
    import shutil
    from storage.dashboard_store import delete_all_dashboard_data
    from pipeline.connection_manager import close_pool as cm_close_pool

    try:
        d       = request.get_json() or {}
        db_id   = d.get("db_id")
        org_id  = getattr(g, "org_id", None) or d.get("org_id")
        user_id = getattr(g, "user_id", None)

        if not db_id or not org_id:
            return jsonify({"success": False, "error": "db_id and org_id are required"}), 400

        _here = os.path.dirname(os.path.abspath(__file__))

        vs = _vector_store
        if vs is None:
            from services.vector_store import VectorStore
            vs = VectorStore()

        sc = _semantic_cache
        if sc is None:
            from services.semantic_cache import SemanticCache
            sc = SemanticCache()

        # ── Database deletion ─────────────────────────────────────────────────
        cfg = db_registry.get_db_config(str(db_id))
        if not cfg:
            return jsonify({"success": False, "error": "Database connection not found"}), 404

        # 0. For uploaded datasets: DROP the dedicated schema (and all its tables)
        #    Uploads live as a schema inside the shared DATABASE_URL database — not a
        #    separate database — so we DROP SCHEMA ... CASCADE, not DROP DATABASE.
        if cfg.get("provider") == "local_upload":
            try:
                from sqlalchemy import create_engine, text as sa_text
                schema_to_drop = cfg.get("schema_name", "")
                db_url = os.getenv("DATABASE_URL", "")
                if schema_to_drop and schema_to_drop.startswith("upl_") and db_url:
                    drop_engine = create_engine(db_url)
                    with drop_engine.connect() as conn:
                        conn.execute(sa_text(f'DROP SCHEMA IF EXISTS "{schema_to_drop}" CASCADE'))
                        conn.commit()
                    drop_engine.dispose()
                    logger.info(f"delete: dropped uploaded dataset schema '{schema_to_drop}'")
                else:
                    logger.warning(
                        f"delete: skipped schema drop — schema_name='{schema_to_drop}' "
                        f"DATABASE_URL set={bool(db_url)}"
                    )
            except Exception as _e:
                logger.warning(f"delete: failed to drop upload schema (non-fatal): {_e}")

        # 1. Vector store
        try:
            vs.delete_by_org_db(org_id=org_id, db_id=str(db_id))
            logger.info(f"delete: removed vector entries for db_id='{db_id}'")
        except Exception as _e:
            logger.warning(f"delete: vector store cleanup failed (non-fatal): {_e}")

        # 2. Semantic cache
        try:
            n = sc.invalidate(org_id=org_id, db_id=str(db_id))
            logger.info(f"delete: invalidated {n} semantic cache entries for db_id='{db_id}'")
        except Exception as _e:
            logger.warning(f"delete: semantic cache cleanup failed (non-fatal): {_e}")

        # 3. All dashboard data — rendered cache + LLM plans + component events
        try:
            delete_all_dashboard_data(org_id=org_id, db_id=str(db_id), user_id=user_id)
            logger.info(f"delete: removed all dashboard data for db_id='{db_id}' user={user_id}")
        except Exception as _e:
            logger.warning(f"delete: dashboard data cleanup failed (non-fatal): {_e}")

        # 5. Schema data file
        try:
            schema_file = os.path.normpath(
                os.path.join(_here, "..", "..", "pipeline", "schema_data", org_id, f"{db_id}_desc.json")
            )
            if os.path.exists(schema_file):
                os.remove(schema_file)
                logger.info(f"delete: removed schema_data file: {schema_file}")
        except Exception as _e:
            logger.warning(f"delete: schema_data file removal failed (non-fatal): {_e}")

        # 6. Dashboard scripts audit folder
        try:
            scripts_dir = os.path.normpath(
                os.path.join(_here, "..", "..", "storage", "dashboard_scripts", org_id, str(db_id))
            )
            if os.path.isdir(scripts_dir):
                shutil.rmtree(scripts_dir)
                logger.info(f"delete: removed dashboard_scripts folder: {scripts_dir}")
        except Exception as _e:
            logger.warning(f"delete: dashboard_scripts folder removal failed (non-fatal): {_e}")

        # 7. Connection pool
        try:
            cm_close_pool(str(db_id))
            logger.info(f"delete: released connection pool for db_id='{db_id}'")
        except Exception as _e:
            logger.warning(f"delete: connection pool release failed (non-fatal): {_e}")

        # 8. Registry record — last step so everything else is gone first
        removed = db_registry.delete_db(str(db_id), org_id, user_id=user_id)
        if not removed:
            return jsonify({"success": False, "error": "Failed to remove database record"}), 500

        logger.info(f"delete: db_id='{db_id}' fully removed for org='{org_id}'")
        return jsonify({"success": True, "message": "Database connection removed successfully"}), 200

    except Exception as e:
        logger.error(f"delete_database error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/update", methods=["POST"])
@require_auth
def update_database():
    """
    Update editable fields for a registered database.
    Body: { db_id, org_id, display_name, dashboard_mode? }
    """
    try:
        d              = request.get_json() or {}
        db_id          = d.get("db_id")
        org_id         = getattr(g, "org_id", None) or d.get("org_id")
        display_name   = d.get("display_name", "").strip()
        dashboard_mode = d.get("dashboard_mode")  # optional: "static" | "realtime"

        if not db_id or not org_id:
            return jsonify({"success": False, "error": "db_id and org_id are required"}), 400
        if not display_name:
            return jsonify({"success": False, "error": "display_name cannot be empty"}), 400
        if dashboard_mode and dashboard_mode not in ("static", "realtime"):
            return jsonify({"success": False, "error": "dashboard_mode must be 'static' or 'realtime'"}), 400

        cfg = db_registry.get_db_config(str(db_id))
        if not cfg:
            return jsonify({"success": False, "error": "Database not found"}), 404

        db_registry.update_display_name(str(db_id), org_id, display_name)
        if dashboard_mode:
            db_registry.update_dashboard_mode(str(db_id), org_id, dashboard_mode)
        logger.info(f"update: db_id='{db_id}' display_name → '{display_name}' dashboard_mode → '{dashboard_mode}'")
        return jsonify({"success": True, "message": "Database updated successfully"}), 200

    except Exception as e:
        logger.error(f"update_database error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/set-default", methods=["POST"])
@require_auth
def set_default_database():
    """
    Set one database as the default for the org (clears all others).
    Body: { db_id, org_id }  — pass db_id=null to clear without setting a new default.
    """
    try:
        d       = request.get_json() or {}
        db_id   = d.get("db_id")
        org_id  = getattr(g, "org_id", None) or d.get("org_id")
        user_id = getattr(g, "user_id", "") or ""

        if not org_id:
            return jsonify({"success": False, "error": "org_id is required"}), 400

        if db_id:
            cfg = db_registry.get_db_config(str(db_id))
            if not cfg:
                return jsonify({"success": False, "error": "Database not found"}), 404
            db_registry.set_default_db(str(db_id), org_id, user_id=user_id)
            logger.info(f"set-default: db_id='{db_id}' marked as default for org='{org_id}' user='{user_id}'")
        else:
            db_registry.clear_default_db(org_id, user_id=user_id)
            logger.info(f"set-default: cleared default for org='{org_id}' user='{user_id}'")

        return jsonify({"success": True}), 200

    except Exception as e:
        logger.error(f"set_default_database error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/table-data", methods=["POST"])
@require_auth
def get_table_data():
    """
    Fetch up to 10 sample rows for a given table from a database connection.
    Body: { db_id, org_id, table_name }
    """
    try:
        from pipeline.connection_manager import get_connection, release_connection
        import datetime
        from decimal import Decimal

        d = request.get_json() or {}
        db_id = d.get("db_id")
        org_id = getattr(g, "org_id", None) or d.get("org_id")
        table_name = d.get("table_name")

        if not db_id or not org_id or not table_name:
            return jsonify({"success": False, "error": "db_id, org_id, and table_name are required"}), 400

        cfg = db_registry.get_db_config(str(db_id))
        if not cfg:
            return jsonify({"success": False, "error": "Database connection not found"}), 404

        db_type = cfg.get("db_type")
        schema_name = cfg.get("schema_name", "public")

        # Build SELECT query safely
        if db_type == "postgresql":
            if schema_name:
                query = f'SELECT * FROM "{schema_name}"."{table_name}" LIMIT 10'
            else:
                query = f'SELECT * FROM "{table_name}" LIMIT 10'
        elif db_type == "mysql":
            query = f'SELECT * FROM `{table_name}` LIMIT 10'
        elif db_type in ("oracle", "oracledb"):
            query = f'SELECT * FROM "{table_name}" FETCH FIRST 10 ROWS ONLY'
        else:  # sqlite or fallback
            query = f'SELECT * FROM "{table_name}" LIMIT 10'

        conn = None
        columns_info = []
        sample_rows = []

        try:
            conn = get_connection(str(db_id))
            cur = conn.cursor()
            
            logger.info(f"get_table_data: Executing sample query: {query}")
            cur.execute(query)
            
            if cur.description:
                cols = [desc[0] for desc in cur.description]
                rows = cur.fetchall()
                
                # Fetch row values and serialize
                def serialize_val(val):
                    if isinstance(val, (datetime.datetime, datetime.date, datetime.time)):
                        return val.isoformat()
                    if isinstance(val, Decimal):
                        return float(val)
                    if isinstance(val, bytes):
                        return val.decode('utf-8', errors='ignore')
                    return val
                    
                for row in rows:
                    sample_rows.append({cols[i]: serialize_val(row[i]) for i in range(len(cols))})
                    
                columns_info = [{"name": name} for name in cols]
            
            cur.close()
            
        finally:
            if conn:
                release_connection(str(db_id), conn)

        return jsonify({
            "success": True,
            "columns": columns_info,
            "rows": sample_rows
        }), 200

    except Exception as e:
        logger.error(f"get_table_data error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500




