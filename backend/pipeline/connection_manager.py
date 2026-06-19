"""
connection_manager.py
=====================
Manages database connection pools for multiple registered databases.
Each db_id gets its own ThreadedConnectionPool.
Supports: PostgreSQL, MySQL, Oracle DB, SQLite.
"""

import os
import time
import sqlite3
import threading
from typing import Dict, Optional, Callable
from utils.logger import logger
import traceback

# Retry settings for pool exhaustion fallback
_POOL_RETRY_ATTEMPTS = 5
_POOL_RETRY_DELAY    = 0.2   # seconds between retries (exponential backoff applied)
_POOL_INIT_RETRY_ATTEMPTS = 3
_POOL_INIT_RETRY_DELAY = 2.0  # initial delay for init failures

try:
    import psycopg2
    from psycopg2 import pool as pg_pool
    HAS_PSYCOPG2 = True
except ImportError:
    HAS_PSYCOPG2 = False

try:
    import mysql.connector
    from mysql.connector import pooling as mysql_pooling
    HAS_MYSQL = True
except ImportError:
    HAS_MYSQL = False

try:
    # pyrefly: ignore [missing-import]
    import cx_Oracle
    HAS_ORACLE = True
except ImportError:
    HAS_ORACLE = False


# ---------------------------------------------------------------------------
# DB Config registry: db_id → config dict
# Populated at runtime via register_db() — NEVER hardcoded
# ---------------------------------------------------------------------------
_db_registry: Dict[str, dict] = {}

# Pool storage: db_id → pool object (type depends on db_type)
_pools: Dict[str, object] = {}

# Lock to prevent race conditions during pool initialization
_pool_lock = threading.Lock()

# db_id → db_type, stored at pool creation so close_pool never
# depends on get_db_config (which can fail if the registry was already evicted).
_pool_meta: Dict[str, str] = {}

# Tracks direct fallback connections (opened when pool is exhausted).
# Stored as actual objects — not id() — so there is no risk of id reuse after GC.
# psycopg2 connection objects are C extensions and don't support arbitrary attrs.
_fallback_connections: set = set()


def register_db(
    db_id: str,
    db_type: str,
    host: str,
    port: int,
    database: str,
    schema_name: str,
    username: str,
    password: str,
    ssl_mode: bool = True,
    org_id: str = ""
) -> None:
    """
    Registers a new database config. Pool is created lazily on first use.

    Args:
        db_id:       Unique identifier for this DB registration.
        db_type:     "postgresql" | "mysql" | "oracledb" | "sqlite"
        host:        Database host address.
        port:        Database port number.
        database:    Actual database/catalog name.
        schema_name: Schema/namespace to use (e.g. "legal_saas", "public").
        username:    DB username.
        password:    DB password (should be encrypted at rest).
        ssl_mode:    Whether to use SSL.
        org_id:      Organization this DB belongs to.
    """
    _db_registry[db_id] = {
        "db_type":     db_type,
        "host":        host,
        "port":        port,
        "database":    database,
        "schema_name": schema_name,
        "username":    username,
        "password":    password,
        "ssl_mode":    ssl_mode,
        "org_id":      org_id,
    }
    logger.info(f"ConnectionManager: Registered db_id='{db_id}' ({db_type}) for org='{org_id}'")


def get_db_config(db_id: str) -> dict:
    """
    Returns the config dict for a registered db_id.
    Falls back to registered_databases table if not in memory (e.g. after server restart).
    """
    if db_id in _db_registry:
        return _db_registry[db_id]

    try:
        from pipeline.db_registry import DBRegistry
        row = DBRegistry().get_db_config(db_id)
        if row:
            _db_registry[db_id] = {
                "db_type":     row["db_type"],
                "host":        row["host"],
                "port":        row["port"],
                "database":    row["database_name"],
                "schema_name": row.get("schema_name", "public"),
                "username":    row["username"],
                "password":    row["password"],
                "ssl_mode":    row.get("ssl_mode", True),
                "org_id":      row.get("org_id", ""),
            }
            logger.info(f"ConnectionManager: Restored db_id='{db_id}' config from DB")
            return _db_registry[db_id]
    except Exception as e:
        logger.warning(f"ConnectionManager: DB fallback for db_id='{db_id}' failed — {e}")

    raise KeyError(f"db_id '{db_id}' is not registered and could not be loaded from DB.")


def _build_postgres_pool(cfg: dict, db_id: str):
    if not HAS_PSYCOPG2:
        raise ImportError("psycopg2 is not installed. Run: pip install psycopg2-binary")
    ssl = "require" if cfg["ssl_mode"] else "disable"
    conn_str = (
        f"host={cfg['host']} port={cfg['port']} dbname={cfg['database']} "
        f"user={cfg['username']} password={cfg['password']} sslmode={ssl} "
        f"connect_timeout=10"
    )
    # min=0, max=5 — balanced for shared/managed databases (DigitalOcean reserves slots for SUPERUSER)
    # Supports concurrent user queries + background metadata extraction
    # Using minconn=0 prevents massive connection exhaustion when many databases are registered.
    pool = pg_pool.ThreadedConnectionPool(0, 5, conn_str)
    pool._fallback_conn_str = conn_str
    return pool


def _build_mysql_pool(cfg: dict, db_id: str):
    if not HAS_MYSQL:
        raise ImportError("mysql-connector-python is not installed.")
    return mysql_pooling.MySQLConnectionPool(
        pool_name=f"pool_{db_id}",
        pool_size=5,  # Balanced for shared/managed databases
        host=cfg["host"],
        port=cfg["port"],
        database=cfg["database"],
        user=cfg["username"],
        password=cfg["password"],
        ssl_disabled=not cfg["ssl_mode"]
    )


def _build_oracle_pool(cfg: dict, db_id: str):
    if not HAS_ORACLE:
        raise ImportError("cx_Oracle is not installed.")
    dsn = cx_Oracle.makedsn(cfg["host"], cfg["port"], service_name=cfg["database"])
    return cx_Oracle.SessionPool(
        user=cfg["username"],
        password=cfg["password"],
        dsn=dsn,
        min=2, max=10, increment=1,
        encoding="UTF-8"
    )


def _init_pool(db_id: str) -> None:
    """Lazily creates the connection pool for a db_id with exponential backoff on failure."""
    if db_id in _pools:
        return

    with _pool_lock:
        # Double-check inside the lock to prevent race conditions
        if db_id in _pools:
            return

        cfg = get_db_config(db_id)
        db_type = cfg["db_type"]

        # For PostgreSQL, retry with exponential backoff if pool initialization fails
        # (handles DigitalOcean connection slot exhaustion gracefully)
        last_err = None
        if db_type == "postgresql":
            for attempt in range(1, _POOL_INIT_RETRY_ATTEMPTS + 1):
                try:
                    _pools[db_id] = _build_postgres_pool(cfg, db_id)
                    _pool_meta[db_id] = "postgresql"
                    logger.info(f"ConnectionManager: Pool initialized for db_id='{db_id}' (postgresql) on attempt {attempt}")
                    return
                except Exception as e:
                    last_err = e
                    if attempt < _POOL_INIT_RETRY_ATTEMPTS:
                        delay = _POOL_INIT_RETRY_DELAY * (2 ** (attempt - 1))  # exponential backoff
                        logger.warning(
                            f"ConnectionManager: Pool init failed for db_id='{db_id}' "
                            f"(attempt {attempt}/{_POOL_INIT_RETRY_ATTEMPTS}) — "
                            f"retrying in {delay:.1f}s... ({e})"
                        )
                        time.sleep(delay)
                    else:
                        logger.error(
                            f"ConnectionManager: Pool init failed for db_id='{db_id}' "
                            f"after {_POOL_INIT_RETRY_ATTEMPTS} attempts: {e}"
                        )
            raise last_err

        # For non-PostgreSQL databases, no retry (they handle failures differently)
        try:
            if db_type == "mysql":
                _pools[db_id] = _build_mysql_pool(cfg, db_id)
            elif db_type == "oracledb":
                _pools[db_id] = _build_oracle_pool(cfg, db_id)
            elif db_type == "sqlite":
                _pools[db_id] = cfg["database"]  # SQLite uses file path as "pool"
            else:
                raise ValueError(f"Unsupported db_type: '{db_type}'")
            _pool_meta[db_id] = db_type
            logger.info(f"ConnectionManager: Pool initialized for db_id='{db_id}' ({db_type})")
        except Exception as e:
            logger.error(f"ConnectionManager: Failed to init pool for db_id='{db_id}': {e}")
            raise


def get_connection(db_id: str):
    """
    Returns a live database connection for the given db_id.
    Pool is initialized on first call.

    For PostgreSQL, if the pool is exhausted the call retries up to
    _POOL_RETRY_ATTEMPTS times (sleeping _POOL_RETRY_DELAY seconds between
    each attempt).  If still exhausted after all retries, a direct (non-pooled)
    fallback connection is opened so the caller never receives a PoolError.
    Fallback connections are marked with ``_is_fallback = True`` so that
    release_connection() knows to close them directly instead of returning
    them to the pool.
    """
    _init_pool(db_id)
    cfg = get_db_config(db_id)
    db_type = cfg["db_type"]

    if db_type == "postgresql":
        pool = _pools[db_id]
        last_err = None
        for attempt in range(1, _POOL_RETRY_ATTEMPTS + 1):
            try:
                conn = pool.getconn()
                if getattr(conn, 'closed', 0):
                    logger.warning(f"ConnectionManager: stale connection for db_id='{db_id}' — discarding")
                    try:
                        pool.putconn(conn, close=True)
                    except Exception:
                        pass
                    conn = pool.getconn()
                return conn
            except pg_pool.PoolError as e:
                # Only catch actual pool exhaustion errors
                last_err = e
                if attempt < _POOL_RETRY_ATTEMPTS:
                    delay = _POOL_RETRY_DELAY * (1.5 ** (attempt - 1))  # exponential backoff: 0.2s, 0.3s, 0.45s, ...
                    logger.warning(
                        f"ConnectionManager: pool exhausted for db_id='{db_id}' "
                        f"(attempt {attempt}/{_POOL_RETRY_ATTEMPTS}) — retrying in {delay:.2f}s..."
                    )
                    time.sleep(delay)
                else:
                    logger.warning(
                        f"ConnectionManager: pool exhausted after {_POOL_RETRY_ATTEMPTS} attempts, "
                        f"opening direct fallback connection..."
                    )

        # All retries failed — open a direct fallback connection
        logger.warning(
            f"ConnectionManager: opening direct fallback connection for "
            f"db_id='{db_id}' after {_POOL_RETRY_ATTEMPTS} failed pool attempts."
        )
        try:
            conn_str = getattr(pool, '_fallback_conn_str', None)
            if conn_str:
                conn = psycopg2.connect(conn_str)
            else:
                # Reconstruct from config if conn_str wasn't stored
                ssl = "require" if cfg["ssl_mode"] else "disable"
                conn = psycopg2.connect(
                    host=cfg["host"], port=cfg["port"],
                    dbname=cfg["database"],
                    user=cfg["username"], password=cfg["password"],
                    sslmode=ssl
                )
            _fallback_connections.add(conn)
            return conn
        except Exception as fallback_err:
            logger.error(
                f"ConnectionManager: fallback connection also failed for "
                f"db_id='{db_id}': {fallback_err}"
            )
            raise last_err  # re-raise original pool error

    elif db_type == "mysql":
        return _pools[db_id].get_connection()
    elif db_type == "oracledb":
        return _pools[db_id].acquire()
    elif db_type == "sqlite":
        return sqlite3.connect(_pools[db_id])
    else:
        raise ValueError(f"Unsupported db_type: '{db_type}'")


def release_connection(db_id: str, conn) -> None:
    """
    Returns a connection back to the pool.
    Fallback connections (opened directly when pool was exhausted) are closed
    directly instead of being returned to the pool.
    """
    if conn is None:
        return
    try:
        cfg = get_db_config(db_id)
        db_type = cfg["db_type"]

        if db_type == "postgresql":
            if conn in _fallback_connections:
                # Direct fallback — close instead of returning to pool
                _fallback_connections.discard(conn)
                try:
                    conn.close()
                except Exception:
                    pass
            else:
                # Reset any open/errored transaction before returning to pool
                # so the next caller never gets a dirty connection.
                try:
                    from psycopg2.extensions import TRANSACTION_STATUS_INERROR, TRANSACTION_STATUS_UNKNOWN
                    tstatus = conn.get_transaction_status()
                    if tstatus in (TRANSACTION_STATUS_INERROR, TRANSACTION_STATUS_UNKNOWN):
                        conn.rollback()
                except Exception:
                    pass
                _pools[db_id].putconn(conn)
        elif db_type == "mysql":
            conn.close()
        elif db_type == "oracledb":
            _pools[db_id].release(conn)
        elif db_type == "sqlite":
            conn.close()
    except Exception as e:
        logger.error(f"ConnectionManager: release_connection error for db_id='{db_id}': {e}")
        try:
            conn.close()
        except Exception:
            pass


def close_pool(db_id: str, evict_registry: bool = True) -> None:
    """
    Closes and removes the pool for a db_id.
    If evict_registry is True, also evicts it from the in-memory registry
    so stale entries cannot recreate a pool after deletion.
    """
    try:
        if db_id in _pools:
            db_type = _pool_meta.pop(db_id, "postgresql")
            if db_type == "postgresql":
                _pools[db_id].closeall()
            elif db_type == "oracledb":
                _pools[db_id].close()
            del _pools[db_id]
            logger.info(f"ConnectionManager: Pool closed for db_id='{db_id}'")
    except Exception as e:
        logger.error(f"ConnectionManager: close_pool error for db_id='{db_id}': {e}")
    finally:
        if evict_registry:
            _db_registry.pop(db_id, None)


def test_connection(
    db_type: str, host: str, port: int, database: str,
    schema_name: str, username: str, password: str, ssl_mode: bool = True
) -> tuple:
    """
    Tests a DB connection without registering it.
    Returns (success: bool, error_message: str).
    """
    conn = None
    try:
        temp_id = "__test__"
        register_db(temp_id, db_type, host, port, database,
                    schema_name, username, password, ssl_mode)
        conn = get_connection(temp_id)

        if db_type in ("postgresql", "mysql"):
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchall()  # Consume results to avoid 'Unread result found' in MySQL
            cur.close()
        elif db_type == "oracledb":
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM DUAL")
            cur.fetchall()  # Consume results
            cur.close()
        elif db_type == "sqlite":
            conn.execute("SELECT 1")

        return True, ""
    except Exception as e:
        return False, str(e)
    finally:
        if conn:
            try:
                release_connection("__test__", conn)
            except Exception:
                pass
        close_pool("__test__")
        _db_registry.pop("__test__", None)


def fetch_db_context(db_id: str) -> dict:
    """
    Fetch comprehensive DB context in a single connection round-trip:
      - version    : server version string
      - collation  : database/session collation (affects case-sensitivity of queries)
      - sql_mode   : MySQL sql_mode flags (e.g. ONLY_FULL_GROUP_BY, STRICT_TRANS_TABLES)
      - timezone   : server/session timezone

    All fields default to "" on failure so callers can treat them as optional.
    """
    ctx = {"version": "", "collation": "", "sql_mode": "", "timezone": ""}
    if db_id not in _db_registry:
        return ctx

    db_type = _db_registry[db_id].get("db_type", "postgresql")
    conn    = None
    try:
        conn = get_connection(db_id)
        cur  = conn.cursor()

        if db_type == "postgresql":
            cur.execute("SELECT version()")
            row = cur.fetchone()
            if row:
                v = str(row[0])
                ctx["version"] = v.split(",")[0].strip() if "," in v else v.strip()

            cur.execute("SELECT datcollate FROM pg_database WHERE datname = current_database()")
            row = cur.fetchone()
            if row:
                ctx["collation"] = str(row[0]).strip()

            cur.execute("SHOW timezone")
            row = cur.fetchone()
            if row:
                ctx["timezone"] = str(row[0]).strip()

        elif db_type == "mysql":
            cur.execute(
                "SELECT @@version, @@collation_database, @@sql_mode, @@session.time_zone"
            )
            row = cur.fetchone()
            if row:
                ctx["version"]   = str(row[0]).strip() if row[0] else ""
                ctx["collation"] = str(row[1]).strip() if row[1] else ""
                ctx["sql_mode"]  = str(row[2]).strip() if row[2] else ""
                ctx["timezone"]  = str(row[3]).strip() if row[3] else ""

        elif db_type == "sqlite":
            cur.execute("SELECT sqlite_version()")
            row = cur.fetchone()
            if row:
                ctx["version"] = f"SQLite {row[0]}"

        elif db_type == "oracledb":
            cur.execute("SELECT banner FROM v$version WHERE ROWNUM = 1")
            row = cur.fetchone()
            if row:
                ctx["version"] = str(row[0]).strip()

        cur.close()
        logger.debug(
            f"ConnectionManager: db_context for db_id='{db_id}': "
            f"ver={ctx['version'][:40]} col={ctx['collation']} mode={ctx['sql_mode'][:40]}"
        )

    except Exception as e:
        logger.warning(f"ConnectionManager: fetch_db_context failed for db_id='{db_id}': {e}")
    finally:
        if conn is not None:
            release_connection(db_id, conn)

    return ctx


def fetch_db_version(db_id: str) -> str:
    """
    Query the database server for its version string.
    Returns a short version string (e.g. "PostgreSQL 16.2", "MySQL 8.0.36").
    Returns empty string on any failure so callers can treat it as optional.
    """
    if db_id not in _db_registry:
        return ""

    db_type = _db_registry[db_id].get("db_type", "postgresql")
    conn = None
    try:
        conn = get_connection(db_id)
        cur = conn.cursor()

        if db_type == "postgresql":
            cur.execute("SELECT version()")
        elif db_type == "mysql":
            cur.execute("SELECT version()")
        elif db_type == "sqlite":
            cur.execute("SELECT sqlite_version()")
        elif db_type == "oracledb":
            cur.execute("SELECT banner FROM v$version WHERE ROWNUM = 1")
        else:
            cur.execute("SELECT version()")

        row = cur.fetchone()
        cur.close()
        version_raw = str(row[0]).strip() if row else ""

        # Shorten long PostgreSQL strings: keep only up to first blank-line block
        if db_type == "postgresql" and "," in version_raw:
            version_raw = version_raw.split(",")[0].strip()

        logger.debug(f"ConnectionManager: version for db_id='{db_id}': {version_raw[:80]}")
        return version_raw

    except Exception as e:
        logger.warning(f"ConnectionManager: fetch_db_version failed for db_id='{db_id}': {e}")
        return ""
    finally:
        if conn is not None:
            release_connection(db_id, conn)
