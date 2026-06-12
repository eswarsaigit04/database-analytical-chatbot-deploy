"""
auth/routes.py
==============
Authentication via SuperTokens (EmailPassword + Session recipes).

On signup:
  - SuperTokens handles password hashing and session creation.
  - Post-signup hook inserts name/org_name/org_id into users_dataquery_signups
    and stores org_id in the SuperTokens session metadata.

require_auth decorator:
  - Validates the SuperTokens httpOnly cookie session.
  - Populates flask.g.user_id and flask.g.org_id from session metadata.
"""

import os
import re
import uuid
import traceback
from functools import wraps

from flask import Blueprint, request, jsonify, g
from utils.logger import logger
from storage.schema_manager import get_db_connection, release_db_connection

from supertokens_python.recipe.session.framework.flask import verify_session
from supertokens_python.recipe.session import SessionContainer
from supertokens_python.recipe.emailpassword.interfaces import (
    APIInterface,
    APIOptions,
    SignUpPostOkResult,
    SignInPostOkResult,
)
from supertokens_python.recipe.emailpassword.types import FormField

auth_blueprint = Blueprint("auth", __name__)


# ---------------------------------------------------------------------------
# Table bootstrap
# ---------------------------------------------------------------------------

def _ensure_users_table():
    query = """
    CREATE TABLE IF NOT EXISTS users_dataquery_signups (
        user_id       TEXT PRIMARY KEY,
        name          TEXT NOT NULL,
        email         TEXT UNIQUE NOT NULL,
        org_id        TEXT UNIQUE NOT NULL,
        org_name      TEXT NOT NULL,
        created_at    TIMESTAMPTZ DEFAULT now()
    );
    """
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(query)
        conn.commit()
        cur.close()
        logger.info("Auth: 'users_dataquery_signups' table ensured.")
    except Exception as e:
        logger.error(f"Auth: Failed to ensure users table — {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            release_db_connection(conn)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-") or "org"


def _generate_org_id(org_name: str) -> str:
    slug = _slugify(org_name)
    suffix = uuid.uuid4().hex[:6]
    return f"{slug}-{suffix}"


# ---------------------------------------------------------------------------
# SuperTokens post-signup hook
# ---------------------------------------------------------------------------

def _get_email_password_override():
    """
    Returns an override for EmailPassword APIInterface that:
    1. Calls the original signUpPOST.
    2. On success, saves user profile into users_dataquery_signups.
    3. Stores org_id into the SuperTokens session metadata.
    """
    def override(original_implementation: APIInterface):
        original_sign_up_post = original_implementation.sign_up_post

        async def sign_up_post(
            form_fields: list[FormField],
            tenant_id: str,
            session,
            should_try_linking_with_session_user,
            api_options: APIOptions,
            user_context: dict,
        ):
            result = await original_sign_up_post(
                form_fields, tenant_id, session,
                should_try_linking_with_session_user, api_options, user_context
            )

            if isinstance(result, SignUpPostOkResult):
                # Extract custom form fields
                fields   = {f.id: f.value for f in form_fields}
                name     = fields.get("name", "").strip()
                org_name = fields.get("org_name", "").strip()
                email    = result.user.emails[0] if result.user.emails else ""
                user_id  = result.user.id
                org_id   = _generate_org_id(org_name)

                # Save to our users table
                conn = None
                try:
                    conn = get_db_connection()
                    cur = conn.cursor()
                    cur.execute(
                        """
                        INSERT INTO users_dataquery_signups
                            (user_id, name, email, org_id, org_name)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (email) DO NOTHING
                        """,
                        (user_id, name, email, org_id, org_name),
                    )
                    conn.commit()
                    cur.close()
                    logger.info(f"Auth: Signup profile saved — email='{email}', org_id='{org_id}'")
                except Exception as e:
                    logger.error(f"Auth: Failed to save signup profile — {e}\n{traceback.format_exc()}")
                    if conn:
                        conn.rollback()
                finally:
                    if conn:
                        release_db_connection(conn)

                # Store org_id in session metadata so require_auth can read it
                # without a DB query on every request
                try:
                    await result.session.merge_into_access_token_payload(
                        {"org_id": org_id, "org_name": org_name, "name": name}
                    )
                except Exception as e:
                    logger.error(f"Auth: Failed to set session metadata — {e}")

            return result

        original_sign_in_post = original_implementation.sign_in_post

        async def sign_in_post(
            form_fields: list[FormField],
            tenant_id: str,
            session,
            should_try_linking_with_session_user,
            api_options: APIOptions,
            user_context: dict,
        ):
            result = await original_sign_in_post(
                form_fields, tenant_id, session,
                should_try_linking_with_session_user, api_options, user_context
            )

            if isinstance(result, SignInPostOkResult):
                user_id = result.user.id
                # Fetch org_id from our table and inject into the session token
                conn = None
                try:
                    conn = get_db_connection()
                    cur = conn.cursor()
                    cur.execute(
                        "SELECT org_id, org_name, name FROM users_dataquery_signups WHERE user_id = %s",
                        (user_id,),
                    )
                    row = cur.fetchone()
                    cur.close()
                    if row:
                        await result.session.merge_into_access_token_payload(
                            {"org_id": row[0], "org_name": row[1], "name": row[2]}
                        )
                        logger.info(f"Auth: Login — injected org_id='{row[0]}' into session for user='{user_id}'")
                    else:
                        logger.warning(f"Auth: Login — no profile found for user_id='{user_id}'")
                except Exception as e:
                    logger.error(f"Auth: Failed to inject org_id on login — {e}\n{traceback.format_exc()}")
                finally:
                    if conn:
                        release_db_connection(conn)

            return result

        original_implementation.sign_up_post = sign_up_post
        original_implementation.sign_in_post = sign_in_post
        return original_implementation

    return override


# ---------------------------------------------------------------------------
# SuperTokens init (called from app.py)
# ---------------------------------------------------------------------------

def init_supertokens(app):
    from supertokens_python import init, InputAppInfo, SupertokensConfig
    from supertokens_python.recipe import emailpassword, session
    from supertokens_python.recipe.emailpassword import InputFormField
    from supertokens_python.framework.flask import Middleware

    connection_uri = os.getenv("SUPERTOKENS_CONNECTION_URI", "http://localhost:3567")
    
    # Fallback to localhost if the configured connection URI hostname is not resolvable
    # (e.g. 'supertokens' container name used in Docker but running Flask on host)
    import socket
    from urllib.parse import urlparse
    try:
        parsed_uri = urlparse(connection_uri)
        if parsed_uri.hostname:
            socket.getaddrinfo(parsed_uri.hostname, parsed_uri.port or 80)
    except socket.gaierror:
        logger.warning(f"Auth: SuperTokens host '{parsed_uri.hostname}' not resolvable. Falling back to localhost.")
        if parsed_uri.port:
            connection_uri = f"{parsed_uri.scheme}://localhost:{parsed_uri.port}"
        else:
            connection_uri = f"{parsed_uri.scheme}://localhost"

    api_domain = os.getenv("SUPERTOKENS_API_DOMAIN", "http://localhost:5000")
    website_domain = os.getenv("SUPERTOKENS_WEBSITE_DOMAIN", "http://localhost:3000")
    cookie_domain = os.getenv("SUPERTOKENS_COOKIE_DOMAIN", None)
    if not cookie_domain:  # If empty or None, keep it None so ST defaults to request domain
        cookie_domain = None
    cookie_secure = os.getenv("SUPERTOKENS_COOKIE_SECURE", "false").lower() == "true"

    init(
        app_info=InputAppInfo(
            app_name="DataQuery AI",
            api_domain=api_domain,
            website_domain=website_domain,
            api_base_path="/api/auth",
            website_base_path="/auth",
        ),
        supertokens_config=SupertokensConfig(
            connection_uri=connection_uri,
        ),
        framework="flask",
        recipe_list=[
            session.init(
                cookie_domain=cookie_domain,
                cookie_same_site="lax",
                cookie_secure=cookie_secure,
                get_token_transfer_method=lambda *_: "cookie",
            ),
            emailpassword.init(
                sign_up_feature=emailpassword.InputSignUpFeature(
                    form_fields=[
                        InputFormField(id="name"),
                        InputFormField(id="org_name"),
                    ]
                ),
                override=emailpassword.InputOverrideConfig(
                    apis=_get_email_password_override()
                ),
            ),
        ],
        mode="wsgi",
    )

    Middleware(app)

    # Explicit catch-all so Flask router doesn't 404 before ST's before_request fires.
    # OPTIONS preflight is handled here directly with the correct CORS headers.
    # For all other methods ST's before_request hook intercepts before this body runs.
    @app.route("/api/auth", defaults={"path": ""}, methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"])
    @app.route("/api/auth/<path:path>", methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"])
    def supertokens_catch_all(**_):
        from flask import request as freq, make_response, jsonify
        if freq.method == "OPTIONS":
            res = make_response("", 204)
            origin = freq.headers.get("Origin", "http://localhost:3000")
            res.headers["Access-Control-Allow-Origin"] = origin
            res.headers["Access-Control-Allow-Credentials"] = "true"
            res.headers["Access-Control-Allow-Methods"]     = "GET, POST, PUT, DELETE, PATCH, OPTIONS"
            res.headers["Access-Control-Allow-Headers"]     = "Content-Type, Authorization, rid, fdi-version, anti-csrf, st-auth-mode"
            res.headers["Access-Control-Max-Age"]           = "600"
            return res
        return jsonify({"error": "Not found"}), 404

    logger.info("Auth: SuperTokens initialised.")


# ---------------------------------------------------------------------------
# Auth middleware — replaces the old JWT require_auth decorator
# ---------------------------------------------------------------------------

def require_auth(fn):
    """
    Validates the SuperTokens session cookie.
    Populates g.user_id and g.org_id for use in route handlers.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        from flask import jsonify
        session: SessionContainer = g.supertokens
        g.user_id = session.get_user_id()
        payload   = session.get_access_token_payload()
        g.org_id  = payload.get("org_id", "")

        # Fallback: if org_id missing from token (old session), fetch from DB
        if not g.org_id:
            conn = None
            try:
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute(
                    "SELECT org_id, org_name, name FROM users_dataquery_signups WHERE user_id = %s",
                    (g.user_id,),
                )
                row = cur.fetchone()
                cur.close()
                if row:
                    g.org_id = row[0]
                    session.sync_merge_into_access_token_payload(
                        {"org_id": row[0], "org_name": row[1], "name": row[2]}
                    )
                    logger.info(f"Auth: Restored org_id='{g.org_id}' into access token payload for user_id='{g.user_id}'")
            except Exception as e:
                logger.error(f"Auth: Failed to restore org_id for user_id='{g.user_id}' — {e}")
            finally:
                if conn:
                    release_db_connection(conn)

        if not g.org_id:
            logger.warning(f"Auth: Access denied (403 Forbidden) for user_id='{g.user_id}' because org_id is missing.")
            return jsonify({"success": False, "message": "Forbidden: Organization not configured."}), 403

        return fn(*args, **kwargs)

    return verify_session()(wrapper)


# ---------------------------------------------------------------------------
# /me — returns current user profile from DB
# ---------------------------------------------------------------------------

@auth_blueprint.route("/user-profile", methods=["GET"])
@verify_session()
def me():
    """
    GET /api/auth/user-profile
    Reads user profile from users_dataquery_signups using the ST session user_id.
    """
    try:
        session: SessionContainer = g.supertokens
        user_id = session.get_user_id()

        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                "SELECT user_id, name, email, org_id, org_name FROM users_dataquery_signups WHERE user_id = %s",
                (user_id,),
            )
            row = cur.fetchone()
            cur.close()
        finally:
            if conn:
                release_db_connection(conn)

        if not row:
            return jsonify({"success": False, "message": "User not found."}), 404

        return jsonify({
            "success": True,
            "user": {
                "user_id":  row[0],
                "name":     row[1],
                "email":    row[2],
                "org_id":   row[3],
                "org_name": row[4],
            },
        }), 200

    except Exception as e:
        logger.error(f"me error: {e}\n{traceback.format_exc()}")
        return jsonify({"success": False, "message": "Failed to fetch profile."}), 500
