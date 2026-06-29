"""
pipeline/db_registry.py
=======================
Manages the 'registered_databases' table in the main app PostgreSQL DB.

This stores credentials and sync status for every user-registered database.
Uses the main app connection pool (schema_manager) — NOT the user's own DB.
"""

import base64
import hashlib
from typing import List, Dict, Optional
import traceback

from cryptography.fernet import Fernet, InvalidToken

from utils.logger import logger
from storage.schema_manager import get_db_connection, release_db_connection


# ---------------------------------------------------------------------------
# Symmetric encryption for stored DB credentials
# ---------------------------------------------------------------------------
# The key is read from the DB_CREDS_KEY env var (a 32-byte url-safe base64
# Fernet key). As a fallback for dev, a key is derived from JWT_SECRET so
# credentials are never stored as plaintext even when no explicit key has
# been configured. Encrypted values are prefixed with `fernet$` so legacy
# plaintext rows can still be read.
_PASSWORD_PREFIX = "fernet$"


def _load_fernet() -> Fernet:
    import os
    raw = os.getenv("DB_CREDS_KEY")
    if raw:
        try:
            return Fernet(raw.encode() if isinstance(raw, str) else raw)
        except Exception as e:
            logger.warning(
                f"DBRegistry: invalid DB_CREDS_KEY ({e}); deriving key from JWT_SECRET."
            )
    seed = os.getenv(
        "JWT_SECRET",
        "dataquery-ai-super-secret-key-change-in-prod",
    ).encode()
    derived = base64.urlsafe_b64encode(hashlib.sha256(seed).digest())
    return Fernet(derived)


_fernet = _load_fernet()


def encrypt_secret(plaintext: Optional[str]) -> Optional[str]:
    """Encrypts a string using Fernet, with a marker prefix. Idempotent."""
    if plaintext is None:
        return None
    if isinstance(plaintext, str) and plaintext.startswith(_PASSWORD_PREFIX):
        return plaintext  # already encrypted
    token = _fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")
    return f"{_PASSWORD_PREFIX}{token}"


def decrypt_secret(stored: Optional[str]) -> Optional[str]:
    """Decrypts a Fernet-encrypted string. Legacy plaintext is returned as-is."""
    if stored is None:
        return None
    if not isinstance(stored, str) or not stored.startswith(_PASSWORD_PREFIX):
        return stored
    token = stored[len(_PASSWORD_PREFIX):]
    try:
        return _fernet.decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        logger.error(
            "DBRegistry: failed to decrypt password (key mismatch or corrupted value)."
        )
        raise


class DBRegistry:
    """
    CRUD operations for the 'registered_databases' table.
    Stores credentials and metadata for every user-connected database.
    """

    def __init__(self):
        self._ensure_registry_table()

    def _ensure_registry_table(self):
        """Creates the registered_databases table and applies all column migrations."""
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()

            # ── Step 1: Create table + safe column additions (single commit) ──
            cur.execute("""
                CREATE TABLE IF NOT EXISTS public.registered_databases (
                    db_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                    org_id        TEXT NOT NULL,
                    display_name  TEXT NOT NULL,
                    db_type       TEXT NOT NULL,
                    host          TEXT,
                    port          INTEGER,
                    database_name TEXT,
                    schema_name   TEXT,
                    username      TEXT,
                    password      TEXT,
                    ssl_mode      BOOLEAN DEFAULT TRUE,
                    status        TEXT DEFAULT 'pending',
                    is_default    BOOLEAN DEFAULT FALSE,
                    last_synced_at TIMESTAMPTZ,
                    created_at    TIMESTAMPTZ DEFAULT now()
                );
            """)
            cur.execute("""
                ALTER TABLE public.registered_databases
                    ADD COLUMN IF NOT EXISTS is_default BOOLEAN DEFAULT FALSE;
            """)
            cur.execute("""
                UPDATE public.registered_databases SET is_default = FALSE
                WHERE is_default IS NULL;
            """)
            cur.execute("""
                ALTER TABLE public.registered_databases
                    ADD COLUMN IF NOT EXISTS dashboard_mode TEXT DEFAULT 'static';
            """)
            cur.execute("""
                ALTER TABLE public.registered_databases
                    ADD COLUMN IF NOT EXISTS provider TEXT DEFAULT 'Self-hosted';
            """)
            cur.execute("""
                ALTER TABLE public.registered_databases
                    ADD COLUMN IF NOT EXISTS user_id TEXT NOT NULL DEFAULT '';
            """)
            conn.commit()
            logger.info("DBRegistry: 'registered_databases' schema migrations applied.")

            # ── Step 2: Unique index — separate commit so column additions survive ──
            # If existing rows have duplicate (user_id='', org_id, display_name) from
            # before user_id was added, skip index creation rather than blocking inserts.
            try:
                cur.execute("""
                    CREATE UNIQUE INDEX IF NOT EXISTS uq_registered_databases_user_org_name
                        ON public.registered_databases (user_id, org_id, LOWER(display_name));
                """)
                conn.commit()
            except Exception as idx_err:
                conn.rollback()
                logger.warning(
                    f"DBRegistry: skipped unique index (duplicate legacy rows detected): {idx_err}"
                )

            cur.close()
            logger.info("DBRegistry: 'registered_databases' table ensured.")
        except Exception as e:
            logger.error(f"DBRegistry: Failed to ensure table — {e}")
            logger.error(traceback.format_exc())
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
        finally:
            if conn:
                release_db_connection(conn)

    def register_db(self, config: Dict) -> str:
        """
        Inserts a new database config into the registry.

        Args:
            config: Dict with keys: org_id, display_name, db_type, host, port,
                    database_name, schema_name, username, password, ssl_mode

        Returns:
            The new db_id (UUID string).
        """
        query = """
        INSERT INTO public.registered_databases
            (org_id, user_id, display_name, db_type, host, port, database_name,
             schema_name, username, password, ssl_mode, provider)
        VALUES
            (%(org_id)s, %(user_id)s, %(display_name)s, %(db_type)s, %(host)s, %(port)s,
             %(database_name)s, %(schema_name)s, %(username)s, %(password)s,
             %(ssl_mode)s, %(provider)s)
        RETURNING db_id;
        """
        config = dict(config)
        config.setdefault("provider", "Self-hosted")
        if config.get("password") is not None:
            config["password"] = encrypt_secret(config["password"])

        conn = None
        for attempt in range(1, 3):
            try:
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute(query, config)
                db_id = str(cur.fetchone()[0])
                conn.commit()
                cur.close()
                logger.info(f"DBRegistry: Registered db_id='{db_id}' for org='{config.get('org_id')}'")
                return db_id
            except Exception as e:
                if conn:
                    try: conn.rollback()
                    except Exception: pass
                    release_db_connection(conn)
                    conn = None
                import psycopg2.errors
                if attempt == 1 and isinstance(e, (psycopg2.errors.UndefinedTable, psycopg2.errors.UndefinedColumn)):
                    logger.warning(f"DBRegistry: table or column missing — recreating and retrying. Error: {e}")
                    self._ensure_registry_table()
                    continue
                logger.error(f"DBRegistry: register_db failed — {e}")
                logger.error(traceback.format_exc())
                raise
            finally:
                if conn:
                    release_db_connection(conn)
                    conn = None

    def get_db_config(self, db_id: str) -> Optional[Dict]:
        """Fetches the full config for a specific db_id."""
        query = "SELECT * FROM public.registered_databases WHERE db_id = %s"
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(query, (db_id,))
            cols = [desc[0] for desc in cur.description]
            row = cur.fetchone()
            cur.close()
            if row:
                result = dict(zip(cols, row))
                if result.get("password"):
                    try:
                        result["password"] = decrypt_secret(result["password"])
                    except Exception:
                        pass
                return result
            return None
        except Exception as e:
            logger.error(f"DBRegistry: get_db_config failed for db_id='{db_id}' — {e}")
            return None
        finally:
            if conn:
                release_db_connection(conn)

    def list_databases(self, org_id: str, user_id: str = "") -> List[Dict]:
        """Lists databases for a user within an organization."""
        query = """
        SELECT db_id, org_id, display_name, db_type, host, port, database_name,
               schema_name, status, is_default, dashboard_mode, provider,
               last_synced_at, created_at
        FROM public.registered_databases
        WHERE org_id = %s AND user_id = %s
        ORDER BY created_at DESC
        """
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(query, (org_id, user_id))
            cols = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
            cur.close()
            return [dict(zip(cols, row)) for row in rows]
        except Exception as e:
            logger.error(f"DBRegistry: list_databases failed for org='{org_id}' user='{user_id}' — {e}")
            return []
        finally:
            if conn:
                release_db_connection(conn)

    def update_sync_status(self, db_id: str, status: str) -> None:
        """Updates the sync status and timestamp for a db_id."""
        query = """
        UPDATE public.registered_databases
        SET status = %s, last_synced_at = now()
        WHERE db_id = %s
        """
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(query, (status, db_id))
            conn.commit()
            cur.close()
            logger.info(f"DBRegistry: db_id='{db_id}' status → '{status}'")
        except Exception as e:
            logger.error(f"DBRegistry: update_sync_status failed — {e}")
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
        finally:
            if conn:
                release_db_connection(conn)

    def display_name_exists(self, org_id: str, user_id: str, display_name: str) -> bool:
        """Returns True if display_name is already taken for this user+org (case-insensitive)."""
        query = """
        SELECT 1 FROM public.registered_databases
        WHERE org_id = %s AND user_id = %s AND LOWER(display_name) = LOWER(%s)
        LIMIT 1
        """
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(query, (org_id, user_id, display_name))
            exists = cur.fetchone() is not None
            cur.close()
            return exists
        except Exception as e:
            logger.error(f"DBRegistry: display_name_exists failed — {e}")
            return False
        finally:
            if conn:
                release_db_connection(conn)

    def delete_db(self, db_id: str, org_id: str, user_id: str = "") -> bool:
        """Deletes a registered database record, scoped to user when user_id is provided."""
        if user_id:
            query = "DELETE FROM public.registered_databases WHERE db_id = %s AND org_id = %s AND user_id = %s"
            params = (db_id, org_id, user_id)
        else:
            query = "DELETE FROM public.registered_databases WHERE db_id = %s AND org_id = %s"
            params = (db_id, org_id)
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(query, params)
            deleted = cur.rowcount > 0
            conn.commit()
            cur.close()
            if deleted:
                logger.info(f"DBRegistry: Deleted db_id='{db_id}' user='{user_id}'")
            return deleted
        except Exception as e:
            logger.error(f"DBRegistry: delete_db failed — {e}")
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            return False
        finally:
            if conn:
                release_db_connection(conn)

    def set_default_db(self, db_id: str, org_id: str, user_id: str = "") -> None:
        """Sets one DB as the default for a user; clears all other defaults for that user."""
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                "UPDATE public.registered_databases SET is_default = FALSE WHERE org_id = %s AND user_id = %s",
                (org_id, user_id),
            )
            cur.execute(
                "UPDATE public.registered_databases SET is_default = TRUE WHERE db_id = %s AND org_id = %s AND user_id = %s",
                (db_id, org_id, user_id),
            )
            conn.commit()
            cur.close()
            logger.info(f"DBRegistry: db_id='{db_id}' set as default for org='{org_id}' user='{user_id}'")
        except Exception as e:
            logger.error(f"DBRegistry: set_default_db failed — {e}")
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            raise
        finally:
            if conn:
                release_db_connection(conn)

    def clear_default_db(self, org_id: str, user_id: str = "") -> None:
        """Clears the default flag for all DBs belonging to this user in the org."""
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                "UPDATE public.registered_databases SET is_default = FALSE WHERE org_id = %s AND user_id = %s",
                (org_id, user_id),
            )
            conn.commit()
            cur.close()
        except Exception as e:
            logger.error(f"DBRegistry: clear_default_db failed — {e}")
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            raise
        finally:
            if conn:
                release_db_connection(conn)

    def update_dashboard_mode(self, db_id: str, org_id: str, mode: str) -> None:
        """Updates the dashboard_mode ('static' or 'realtime') for a registered database."""
        if mode not in ("static", "realtime"):
            raise ValueError(f"Invalid dashboard_mode: {mode!r}")
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                "UPDATE public.registered_databases SET dashboard_mode = %s WHERE db_id = %s AND org_id = %s",
                (mode, db_id, org_id),
            )
            conn.commit()
            cur.close()
            logger.info(f"DBRegistry: db_id='{db_id}' dashboard_mode → '{mode}'")
        except Exception as e:
            logger.error(f"DBRegistry: update_dashboard_mode failed — {e}")
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            raise
        finally:
            if conn:
                release_db_connection(conn)

    def update_display_name(self, db_id: str, org_id: str, display_name: str) -> None:
        """Updates the display name of a registered database."""
        query = "UPDATE public.registered_databases SET display_name = %s WHERE db_id = %s AND org_id = %s"
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(query, (display_name, db_id, org_id))
            conn.commit()
            cur.close()
            logger.info(f"DBRegistry: db_id='{db_id}' display_name → '{display_name}'")
        except Exception as e:
            logger.error(f"DBRegistry: update_display_name failed — {e}")
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            raise
        finally:
            if conn:
                release_db_connection(conn)

    def get_all_databases(self) -> list:
        """Returns all registered database rows (all orgs)."""
        query = "SELECT * FROM public.registered_databases ORDER BY created_at"
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(query)
            cols = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
            cur.close()
            results = []
            for row in rows:
                rec = dict(zip(cols, row))
                if rec.get("password"):
                    try:
                        rec["password"] = decrypt_secret(rec["password"])
                    except Exception:
                        # Skip any row whose password cannot be decrypted so
                        # we don't poison the connection-pool restore step.
                        continue
                results.append(rec)
            return results
        except Exception as e:
            logger.error(f"DBRegistry: get_all_databases failed — {e}")
            return []
        finally:
            if conn:
                release_db_connection(conn)
