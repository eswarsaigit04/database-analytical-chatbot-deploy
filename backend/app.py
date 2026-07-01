"""
app.py
======
Database Analytics — Flask application entry point.
"""

import os
from dotenv import load_dotenv

# Load environment variables from the absolute path to backend/.env first,
# BEFORE any database connection, pooling, or routing modules are imported.
_backend_dir = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_backend_dir, ".env"))

from flask import Flask, g
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from utils.logger import logger

# Storage / DB pool
from storage.schema_manager import init_db_pool
from storage.chat_store import ensure_chat_tables
from storage.org_store import ensure_org_tables

# Auth — init_supertokens wires up the ST middleware and recipes
from auth.routes import auth_blueprint, init_supertokens, _ensure_users_table

# Services (shared singletons)
from services.vector_store import VectorStore
from services.semantic_cache import SemanticCache

# Core
from core.orchestrator import Orchestrator

# Pipeline
from pipeline.db_registry import DBRegistry
from pipeline.connection_manager import (
    register_db as cm_register_db,
    get_connection as cm_get_connection,
    release_connection as cm_release_connection,
)

# API route blueprints
from api.routes.chat import chat_blueprint, init_chat_routes
from api.routes.database import db_blueprint, init_db_routes
from api.routes.history import history_blueprint
from api.routes.settings import settings_blueprint
from api.routes.dashboard import dashboard_blueprint, init_dashboard_routes
from api.routes.notifications.routes import notifications_blueprint

# ---------------------------------------------------------------------------
# Flask app
# ---------------------------------------------------------------------------
app = Flask(__name__)

# SuperTokens must be initialised before CORS and blueprints
init_supertokens(app)

# ---------------------------------------------------------------------------
# CORS
# /api/auth/* is handled entirely by SuperTokens middleware (its own CORS).
# All other routes get Flask-CORS with credentials support for the ST cookie.
# ---------------------------------------------------------------------------
from supertokens_python import get_all_cors_headers

_cors_origins_env = os.getenv("CORS_ORIGINS", "http://localhost:3000").strip()
_cors_origins = [o.strip() for o in _cors_origins_env.split(",") if o.strip()]

CORS(
    app,
    origins=_cors_origins,
    supports_credentials=True,
    allow_headers=["Content-Type"] + get_all_cors_headers(),
)
logger.info(f"CORS allowed origins: {_cors_origins}")

# ---------------------------------------------------------------------------
# Rate limiter
# ---------------------------------------------------------------------------
def _rate_limit_key():
    try:
        uid = getattr(g, "user_id", None)
        if uid:
            return f"user:{uid}"
    except Exception:
        pass
    return get_remote_address()

limiter = Limiter(
    key_func=_rate_limit_key,
    app=app,
    default_limits=["500 per hour"],
    storage_uri=os.getenv("LIMITER_STORAGE_URI", "memory://"),
)

from flask import request as flask_request

@limiter.request_filter
def _exempt_preflight():
    return flask_request.method == "OPTIONS"

# ---------------------------------------------------------------------------
# Shared singletons
# ---------------------------------------------------------------------------
init_db_pool()

vector_store = VectorStore()
db_registry  = DBRegistry()
orchestrator = Orchestrator(
    get_conn=cm_get_connection,
    release_conn=cm_release_connection,
)
_semantic_cache: SemanticCache = orchestrator.cache

init_chat_routes(orchestrator, vector_store, _semantic_cache)
init_db_routes(vector_store, _semantic_cache)
init_dashboard_routes(vector_store, cm_get_connection, cm_release_connection)

# ---------------------------------------------------------------------------
# Restore registered DB connection pools from registry on startup
# ---------------------------------------------------------------------------
def _restore_connection_pools() -> None:
    rows = db_registry.get_all_databases()
    restored = 0
    skipped  = 0
    for row in rows:
        db_id = str(row.get("db_id") or "").strip()
        if not db_id:
            continue

        # Validate every required field before attempting registration.
        # Missing or null values in the registry (e.g. after a schema migration)
        # must be caught here, not inside cm_register_db.
        db_type  = str(row.get("db_type")        or "").strip()
        host     = str(row.get("host")            or "").strip()
        port_raw = row.get("port")
        db_name  = str(row.get("database_name")   or "").strip()
        username = str(row.get("username")        or "").strip()
        password = str(row.get("password")        or "")

        missing = [f for f, v in [
            ("db_type", db_type), ("host", host),
            ("port", port_raw),   ("database_name", db_name),
            ("username", username),
        ] if not v and v != 0]
        if missing:
            logger.warning(
                f"_restore_connection_pools: Skipping db_id='{db_id}' — "
                f"missing required fields: {missing}"
            )
            skipped += 1
            continue

        try:
            port = int(port_raw)
        except (TypeError, ValueError):
            logger.warning(
                f"_restore_connection_pools: Skipping db_id='{db_id}' — "
                f"port is not a valid integer: {port_raw!r}"
            )
            skipped += 1
            continue

        try:
            cm_register_db(
                db_id=db_id,
                db_type=db_type,
                host=host,
                port=port,
                database=db_name,
                schema_name=str(row.get("schema_name") or "public"),
                username=username,
                password=password,
                ssl_mode=bool(row.get("ssl_mode", True)),
                org_id=str(row.get("org_id") or ""),
            )
            restored += 1
        except Exception as e:
            logger.warning(
                f"_restore_connection_pools: Could not register db_id='{db_id}' — {e}"
            )
            skipped += 1

    logger.info(
        f"_restore_connection_pools: "
        f"Restored {restored}/{len(rows)} | Skipped {skipped}/{len(rows)} database connections."
    )


_restore_connection_pools()


def _restore_missing_schemas() -> None:
    rows = db_registry.get_all_databases()
    import threading
    import time
    from pipeline.metadata_pipeline import MetadataPipeline

    # Throttle metadata sync threads to avoid cascading connection pool exhaustion
    # Launch one thread at a time with 3-second spacing
    for idx, row in enumerate(rows):
        db_id = str(row.get("db_id", ""))
        org_id = row.get("org_id", "")
        if not db_id or not org_id:
            continue
        try:
            # Fast path: just check if ANY tables exist (limit 1) without loading all
            tables_data = vector_store.get_all_indexed_tables(org_id=org_id, db_id=db_id, limit=1)
            metadatas = tables_data.get("metadatas", []) if tables_data else []
            if not metadatas:
                logger.info(f"Startup: db_id='{db_id}' has no schema in ChromaDB. Scheduling background schema sync...")

                # Wrap in a delayed starter to avoid cascading connection failures
                def _delayed_sync(db_id=db_id, org_id=org_id, db_type=str(row.get("db_type") or "postgresql"),
                                  schema_name=str(row.get("schema_name") or "public")):
                    time.sleep(3.0 * (idx + 1))  # Stagger by 3 seconds per DB
                    try:
                        pipeline = MetadataPipeline(registry=db_registry, vector_store=vector_store)
                        pipeline.run(
                            db_id=db_id,
                            org_id=org_id,
                            db_type=db_type,
                            schema_name=schema_name,
                        )
                    except Exception as e:
                        logger.warning(f"Background schema sync failed for db_id='{db_id}': {e}")

                t = threading.Thread(target=_delayed_sync, daemon=True)
                t.start()
            else:
                # ChromaDB already has schema data — sync is complete.
                # If the registry status is stuck as "syncing" (e.g. server restarted
                # mid-pipeline before the final update_sync_status("synced") call),
                # correct it now so the frontend unblocks immediately.
                current_status = str(row.get("status", ""))
                if current_status == "syncing":
                    logger.info(
                        f"Startup: db_id='{db_id}' has schema in ChromaDB but "
                        f"status='{current_status}'. Correcting to 'synced'."
                    )
                    db_registry.update_sync_status(db_id, "synced")
        except Exception as e:
            logger.warning(f"Startup schema check for db_id='{db_id}' failed: {e}")


# _restore_missing_schemas()

# Ensure application tables exist
ensure_chat_tables()
ensure_org_tables()
_ensure_users_table()

from storage.dashboard_store import ensure_dashboard_table
ensure_dashboard_table()

from api.routes.dashboard.review_store import ensure_review_tables
ensure_review_tables()

from api.routes.notifications.store import ensure_notifications_table
ensure_notifications_table()

# ---------------------------------------------------------------------------
# Register blueprints
# ---------------------------------------------------------------------------
app.register_blueprint(auth_blueprint,          url_prefix="/api/auth")
app.register_blueprint(chat_blueprint)
app.register_blueprint(db_blueprint,            url_prefix="/api/db")
app.register_blueprint(history_blueprint,       url_prefix="/api/chats")
app.register_blueprint(settings_blueprint,      url_prefix="/api/org")
app.register_blueprint(dashboard_blueprint)
app.register_blueprint(notifications_blueprint)

limiter.limit("20 per minute")(chat_blueprint)
limiter.exempt(dashboard_blueprint)

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=5000)
