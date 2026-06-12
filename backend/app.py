"""
app.py
======
Database Analytics — Flask application entry point.
"""

import os

from flask import Flask, g
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv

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

load_dotenv()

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
    for row in rows:
        db_id = str(row.get("db_id", ""))
        if not db_id:
            continue
        try:
            cm_register_db(
                db_id=db_id,
                db_type=row["db_type"],
                host=row["host"],
                port=int(row["port"]),
                database=row["database_name"],
                schema_name=row.get("schema_name", "public"),
                username=row["username"],
                password=row["password"],
                ssl_mode=bool(row.get("ssl_mode", True)),
                org_id=row.get("org_id", ""),
            )
            restored += 1
        except Exception as e:
            logger.warning(f"_restore_connection_pools: Could not restore db_id='{db_id}' — {e}")
    logger.info(f"_restore_connection_pools: Restored {restored}/{len(rows)} database connections.")


_restore_connection_pools()


def _restore_missing_schemas() -> None:
    rows = db_registry.get_all_databases()
    import threading
    from pipeline.metadata_pipeline import MetadataPipeline
    
    for row in rows:
        db_id = str(row.get("db_id", ""))
        org_id = row.get("org_id", "")
        if not db_id or not org_id:
            continue
        try:
            tables_data = vector_store.get_all_indexed_tables(org_id=org_id, db_id=db_id)
            metadatas = tables_data.get("metadatas", []) if tables_data else []
            if not metadatas:
                logger.info(f"Startup: db_id='{db_id}' has no schema in ChromaDB. Triggering background schema sync...")
                pipeline = MetadataPipeline()
                t = threading.Thread(
                    target=pipeline.run,
                    kwargs=dict(
                        db_id=db_id,
                        org_id=org_id,
                        db_type=row["db_type"],
                        schema_name=row.get("schema_name", "public")
                    ),
                    daemon=True,
                )
                t.start()
        except Exception as e:
            logger.warning(f"Startup schema check for db_id='{db_id}' failed: {e}")


_restore_missing_schemas()

# Ensure application tables exist
ensure_chat_tables()
ensure_org_tables()
_ensure_users_table()

from storage.dashboard_store import ensure_dashboard_table
ensure_dashboard_table()

from api.routes.dashboard.review_store import ensure_review_tables
ensure_review_tables()

# ---------------------------------------------------------------------------
# Register blueprints
# ---------------------------------------------------------------------------
app.register_blueprint(auth_blueprint,    url_prefix="/api/auth")
app.register_blueprint(chat_blueprint)
app.register_blueprint(db_blueprint,      url_prefix="/api/db")
app.register_blueprint(history_blueprint, url_prefix="/api/chats")
app.register_blueprint(settings_blueprint, url_prefix="/api/org")
app.register_blueprint(dashboard_blueprint)

limiter.limit("20 per minute")(chat_blueprint)

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=5000)
