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

        # 1. Quick connection test before saving anything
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
                        db_type=db_type, schema_name=schema_name),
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
    try:
        org_id = getattr(g, "org_id", None) or request.args.get("org_id")
        if not org_id:
            return jsonify({"success": False, "message": "org_id is required"}), 400
        dbs = db_registry.list_databases(org_id)
        return jsonify({"success": True, "databases": [
            {**db, "db_id": str(db["db_id"]),
             "sync_status":    db.get("status"),
             "is_default":     bool(db.get("is_default", False)),
             "last_synced_at": str(db["last_synced_at"]) if db.get("last_synced_at") else None,
             "created_at":     str(db["created_at"])     if db.get("created_at")     else None}
            for db in dbs
        ]}), 200
    except Exception as e:
        logger.error(f"list-databases error: {e}")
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
            delete_dashboard(org_id=org_id, db_id=str(db_id))
            logger.info(f"smart-sync: invalidated dashboard cache for db_id='{db_id}'")
        except Exception as _de:
            logger.warning(f"smart-sync: dashboard cache invalidation failed (non-fatal): {_de}")

        pipeline = MetadataPipeline()
        t = threading.Thread(
            target=pipeline.smart_sync,
            kwargs=dict(db_id=str(db_id), org_id=org_id,
                        db_type=db_type, schema_name=schema_name),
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
            delete_dashboard(org_id=org_id, db_id=str(db_id))
            delete_llm_config(org_id=org_id, db_id=str(db_id))
            logger.info(f"reset: Deleted dashboard cache and LLM plan for db_id='{db_id}'")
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
                        db_type=db_type, schema_name=schema_name),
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
        d      = request.get_json() or {}
        db_id  = d.get("db_id")
        org_id = getattr(g, "org_id", None) or d.get("org_id")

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

        # 0. For uploaded datasets: DROP the dedicated PostgreSQL database
        if cfg.get("provider") == "local_upload":
            try:
                from sqlalchemy import create_engine, text as sa_text
                pg_url = (
                    f"postgresql://{cfg['username']}:{cfg['password']}"
                    f"@{cfg['host']}:{cfg['port']}/postgres"
                )
                ac_engine = create_engine(pg_url, isolation_level="AUTOCOMMIT")
                db_name_to_drop = cfg["database_name"]
                with ac_engine.connect() as conn:
                    conn.execute(sa_text(f'DROP DATABASE IF EXISTS "{db_name_to_drop}"'))
                logger.info(f"delete: dropped uploaded dataset PG database '{db_name_to_drop}'")
            except Exception as _e:
                logger.warning(f"delete: failed to drop dataset PG database (non-fatal): {_e}")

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
            delete_all_dashboard_data(org_id=org_id, db_id=str(db_id))
            logger.info(f"delete: removed all dashboard data for db_id='{db_id}'")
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
        removed = db_registry.delete_db(str(db_id), org_id)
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
        d      = request.get_json() or {}
        db_id  = d.get("db_id")
        org_id = getattr(g, "org_id", None) or d.get("org_id")

        if not org_id:
            return jsonify({"success": False, "error": "org_id is required"}), 400

        if db_id:
            cfg = db_registry.get_db_config(str(db_id))
            if not cfg:
                return jsonify({"success": False, "error": "Database not found"}), 404
            db_registry.set_default_db(str(db_id), org_id)
            logger.info(f"set-default: db_id='{db_id}' marked as default for org='{org_id}'")
        else:
            db_registry.clear_default_db(org_id)
            logger.info(f"set-default: cleared default for org='{org_id}'")

        return jsonify({"success": True}), 200

    except Exception as e:
        logger.error(f"set_default_database error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500


@db_blueprint.route("/upload-datasets", methods=["POST"])
@require_auth
def upload_datasets():
    """
    Upload local dataset files (CSV, XLSX), create a PostgreSQL database,
    load them as tables, register the database, and trigger standard sync.
    """
    try:
        org_id = getattr(g, "org_id", None)
        user_id = getattr(g, "user_id", None)

        if not org_id or not user_id:
            return jsonify({"success": False, "error": "Unauthorized session."}), 401

        # Retrieve and validate display_name and database_name
        display_name = request.form.get("display_name") or request.args.get("display_name")
        database_name = request.form.get("database_name") or request.args.get("database_name")

        if not display_name:
            return jsonify({"success": False, "error": "Display name is required."}), 400
        if not database_name:
            return jsonify({"success": False, "error": "Database name is required."}), 400

        # Sanitize database name (alphanumeric and underscores/hyphens only)
        import re
        safe_database_name = re.sub(r'[^a-zA-Z0-9_\-]', '', database_name).strip()
        if not safe_database_name or safe_database_name in ('.', '..'):
            return jsonify({"success": False, "error": "Invalid database name."}), 400

        # Sanitize display name for use as a folder name
        safe_display_name = re.sub(r'[^a-zA-Z0-9_\-\s]', '', display_name).strip()
        if not safe_display_name or safe_display_name in ('.', '..'):
            return jsonify({"success": False, "error": "Invalid display name."}), 400

        # Formulate PostgreSQL database name
        db_name = f"{user_id}-{safe_database_name}"

        # Retrieve connection credentials from environment
        ds_user = os.getenv("DATASET_INSTANCE_USERNAME", "postgres")
        ds_pass = os.getenv("DATASET_INSTANCE_PASSWORD", "Arvya2025")
        ds_host = os.getenv("DATASET_INSTANCE_HOSTNAME", "localhost")
        ds_port = os.getenv("DATASET_INSTANCE_PORT", "5432")

        from sqlalchemy import create_engine, text

        # Step 1: Connect to pg default database to check if database exists
        pg_url = f"postgresql://{ds_user}:{ds_pass}@{ds_host}:{ds_port}/postgres"
        engine = create_engine(pg_url)
        try:
            with engine.connect() as conn:
                result = conn.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :dbname"),
                    {"dbname": db_name}
                )
                exists = result.scalar() is not None
                if exists:
                    return jsonify({"success": False, "error": "database already existed"}), 400
        except Exception as e:
            logger.error(f"Failed to check database existence: {e}")
            return jsonify({"success": False, "error": f"Failed to check database existence: {e}"}), 500

        # Step 2: Create the database
        try:
            ac_engine = create_engine(pg_url, isolation_level="AUTOCOMMIT")
            with ac_engine.connect() as conn:
                conn.execute(text(f'CREATE DATABASE "{db_name}"'))
            logger.info(f"Created dataset database: {db_name}")
        except Exception as e:
            logger.error(f"Failed to create database: {e}")
            return jsonify({"success": False, "error": f"Failed to create database: {e}"}), 500

        # Step 3: Check if files are present in the request
        if not request.files:
            # Cleanup created database on failure
            try:
                with ac_engine.connect() as conn:
                    conn.execute(text(f'DROP DATABASE "{db_name}"'))
            except Exception:
                pass
            return jsonify({"success": False, "error": "No files found in request."}), 400

        uploaded_files = []
        for key in request.files:
            for file in request.files.getlist(key):
                if file and file.filename:
                    uploaded_files.append(file)

        if not uploaded_files:
            # Cleanup database
            try:
                with ac_engine.connect() as conn:
                    conn.execute(text(f'DROP DATABASE "{db_name}"'))
            except Exception:
                pass
            return jsonify({"success": False, "error": "No files selected."}), 400

        # Step 4: Save files temporarily to local storage
        _here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        storage_dir = os.path.join(_here, "dataset_storage", org_id, user_id, safe_display_name)
        os.makedirs(storage_dir, exist_ok=True)

        saved_files = []
        for file in uploaded_files:
            filename = os.path.basename(file.filename)
            if not filename or filename == '.' or filename == '..':
                continue
            save_path = os.path.join(storage_dir, filename)
            file.save(save_path)
            saved_files.append(filename)

        logger.info(f"Temporarily saved {len(saved_files)} files to {storage_dir}")

        # Step 5: Load files as tables into the new database
        import pandas as pd
        from pipeline.local_extractor import sanitize_table_name

        db_url = f"postgresql://{ds_user}:{ds_pass}@{ds_host}:{ds_port}/{db_name}"
        db_engine = create_engine(db_url)

        try:
            for filename in saved_files:
                filepath = os.path.join(storage_dir, filename)
                ext = os.path.splitext(filename)[1].lower()

                if ext == '.csv':
                    df = None
                    for enc in ['utf-8', 'windows-1252', 'latin-1']:
                        try:
                            df = pd.read_csv(filepath, encoding=enc, low_memory=False)
                            break
                        except UnicodeDecodeError:
                            continue
                    if df is None or df.empty:
                        logger.warning(f"Could not load CSV file {filename} or it is empty.")
                        continue

                    # Keep original columns, strip whitespace
                    df.columns = [str(c).strip() if str(c) not in ('', 'nan') else f'col_{i}' for i, c in enumerate(df.columns)]
                    table_name = sanitize_table_name(os.path.splitext(filename)[0])
                    df.to_sql(name=table_name, con=db_engine, if_exists="replace", index=False)
                    logger.info(f"Loaded CSV table {table_name} into database {db_name}")

                elif ext in ('.xlsx', '.xls'):
                    with pd.ExcelFile(filepath) as xl:
                        base_name = sanitize_table_name(os.path.splitext(filename)[0])
                        for sheet in xl.sheet_names:
                            df = xl.parse(sheet)
                            if df.empty:
                                continue

                            df.columns = [str(c).strip() if str(c) not in ('', 'nan') else f'col_{i}' for i, c in enumerate(df.columns)]
                            sheet_san = sanitize_table_name(sheet)
                            if not sheet_san or sheet_san in ('sheet1', 'default'):
                                table_name = base_name
                            else:
                                table_name = f"{base_name}_{sheet_san}"

                            df.to_sql(name=table_name, con=db_engine, if_exists="replace", index=False)
                            logger.info(f"Loaded Excel sheet {sheet} as table {table_name} into database {db_name}")

        except Exception as e:
            logger.error(f"Failed to load datasets into tables: {e}")
            logger.error(traceback.format_exc())
            # Cleanup database
            try:
                with ac_engine.connect() as conn:
                    conn.execute(text(f'DROP DATABASE "{db_name}"'))
            except Exception:
                pass
            # Cleanup temp files
            import shutil
            try:
                if os.path.exists(storage_dir):
                    shutil.rmtree(storage_dir)
            except Exception:
                pass
            return jsonify({"success": False, "error": f"Failed to load datasets into database tables: {e}"}), 500

        # Step 6: Delete temporary files and directories
        import shutil
        try:
            if os.path.exists(storage_dir):
                shutil.rmtree(storage_dir)
            # Remove parent user/org directories if they are empty
            user_dir = os.path.dirname(storage_dir)
            if os.path.exists(user_dir) and not os.listdir(user_dir):
                os.rmdir(user_dir)
            org_dir = os.path.dirname(user_dir)
            if os.path.exists(org_dir) and not os.listdir(org_dir):
                os.rmdir(org_dir)
            logger.info(f"Successfully cleaned up temporary folders for user={user_id}")
        except Exception as cle:
            logger.warning(f"Failed to clean up temporary folders: {cle}")

        # Step 7: Register database in standard config registry and connection pool
        db_config = {
            "org_id": org_id,
            "display_name": display_name,
            "db_type": "postgresql",
            "host": ds_host,
            "port": int(ds_port),
            "database_name": db_name,
            "username": ds_user,
            "password": ds_pass,
            "ssl_mode": False,
            "schema_name": "public",
            "provider": "local_upload",
        }
        db_id = db_registry.register_db(db_config)

        cm_register_db(
            db_id=db_id,
            db_type="postgresql",
            host=ds_host,
            port=int(ds_port),
            database=db_name,
            schema_name="public",
            username=ds_user,
            password=ds_pass,
            ssl_mode=False,
            org_id=org_id,
        )

        # Step 8: Trigger standard metadata sync pipeline in background
        from flask import current_app
        if not current_app.config.get("TESTING"):
            pipeline = MetadataPipeline()
            t = threading.Thread(
                target=pipeline.run,
                kwargs=dict(
                    db_id=db_id,
                    org_id=org_id,
                    db_type="postgresql",
                    schema_name="public"
                ),
                daemon=True,
            )
            t.start()
            logger.info(f"Auto-triggered metadata sync for new postgres dataset db_id='{db_id}'")

        return jsonify({
            "success": True,
            "db_id": db_id,
            "message": f"Successfully loaded {len(saved_files)} file(s) into database {db_name} and registered it.",
            "files": saved_files
        }), 200

    except Exception as e:
        logger.error(f"upload_datasets error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500

@db_blueprint.route("/list-datasets", methods=["GET"])
@require_auth
def list_datasets():
    """
    List all uploaded dataset folder names (which represent display_name)
    for this org_id and user_id.
    """
    try:
        org_id = getattr(g, "org_id", None) or request.args.get("org_id")
        user_id = getattr(g, "user_id", None)

        if not org_id or not user_id:
            return jsonify({"success": False, "error": "Unauthorized session."}), 401

        return jsonify({"success": True, "datasets": []}), 200

    except Exception as e:
        logger.error(f"list_datasets error: {e}")
        logger.error(traceback.format_exc())
        return jsonify({"success": False, "error": str(e)}), 500
