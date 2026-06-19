import psycopg2
import os
import json
import threading
from contextlib import contextmanager
from typing import List, Dict

import uuid
import psycopg2.extras
from urllib.parse import urlencode
from typing import Optional
from psycopg2 import pool
from psycopg2.errorcodes import UNDEFINED_TABLE
from utils.logger import logger
import traceback

from dotenv import load_dotenv
# Load environment variables from the absolute path to backend/.env
_backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_backend_dir, ".env"))


db_pool = None
_pool_semaphore: Optional[threading.Semaphore] = None
_POOL_ACQUIRE_TIMEOUT = 30  # seconds to wait for a free slot before giving up


def _masked_db_url(url: str) -> str:
    """Return DATABASE_URL with the password replaced by *** for safe logging."""
    try:
        from urllib.parse import urlparse
        p = urlparse(url)
        if p.password:
            return url.replace(p.password, "***")
    except Exception:
        pass
    return "<unparseable url>"


def init_db_pool():
    global db_pool, _pool_semaphore
    try:
        if db_pool is None:
            db_url = os.getenv('DATABASE_URL')
            if not db_url:
                logger.critical(
                    "init_db_pool: DATABASE_URL is not set. "
                    "The application cannot connect to PostgreSQL. "
                    "Set DATABASE_URL in backend/.env and restart."
                )
                raise ValueError("DATABASE_URL not found in environment variables")

            min_conn = int(os.getenv("DB_POOL_MIN", "2"))
            # Default 10 — conservative for managed PostgreSQL (DigitalOcean basic allows ~25).
            # The semaphore below acts as the wait queue, so a smaller pool is safe.
            max_conn = int(os.getenv("DB_POOL_MAX", "10"))

            logger.info(
                f"init_db_pool: Connecting to {_masked_db_url(db_url)} "
                f"(minconn={min_conn}, maxconn={max_conn}) …"
            )
            try:
                db_pool = pool.ThreadedConnectionPool(min_conn, max_conn, db_url)
            except psycopg2.OperationalError as e:
                logger.critical(
                    f"init_db_pool: PostgreSQL connection refused — "
                    f"check host, port, credentials, and SSL mode. "
                    f"Target: {_masked_db_url(db_url)} | Error: {e}"
                )
                logger.critical(traceback.format_exc())
                raise
            except Exception as e:
                logger.critical(
                    f"init_db_pool: Unexpected error creating connection pool — {type(e).__name__}: {e}"
                )
                logger.critical(traceback.format_exc())
                raise

            _pool_semaphore = threading.Semaphore(max_conn)
            logger.info(
                f"init_db_pool: Connection pool ready "
                f"(minconn={min_conn}, maxconn={max_conn})."
            )
    except Exception as e:
        logger.error(f"init_db_pool: Pool initialization failed — {type(e).__name__}: {e}")
        return e


def get_db_connection():
    """
    Fetch a connection from the pool.

    Uses a Semaphore as a wait queue — if all slots are taken, callers block
    here (up to _POOL_ACQUIRE_TIMEOUT seconds) rather than getting an immediate
    PoolError. This eliminates the retry loop and cascading-failure risk.
    """
    global db_pool, _pool_semaphore

    if db_pool is None:
        init_db_pool()

    if not db_pool:
        logger.error(
            "get_db_connection: Pool is unavailable (init failed). "
            "Attempting a direct one-shot connection as fallback — "
            "this bypasses pooling and may exhaust database connections under load."
        )
        try:
            return psycopg2.connect(os.getenv('DATABASE_URL'))
        except psycopg2.OperationalError as e:
            logger.critical(
                f"get_db_connection: Direct fallback connection also failed — {e}. "
                f"PostgreSQL is unreachable. Check DATABASE_URL and network."
            )
            raise

    if _pool_semaphore is not None:
        acquired = _pool_semaphore.acquire(timeout=_POOL_ACQUIRE_TIMEOUT)
        if not acquired:
            msg = (
                f"get_db_connection: All {_POOL_ACQUIRE_TIMEOUT}s elapsed waiting for a free "
                f"pool slot. DB_POOL_MAX={os.getenv('DB_POOL_MAX', '10')} — "
                f"either increase the pool size or a query is holding a connection too long."
            )
            logger.error(msg)
            raise TimeoutError(msg)

    try:
        conn = db_pool.getconn()
        if getattr(conn, "closed", 0):
            logger.warning(
                "get_db_connection: Retrieved a closed connection from pool — "
                "discarding and fetching a fresh one."
            )
            try:
                db_pool.putconn(conn, close=True)
            except Exception:
                pass
            conn = db_pool.getconn()
        return conn
    except Exception as e:
        logger.error(
            f"get_db_connection: db_pool.getconn() raised {type(e).__name__}: {e} — "
            f"releasing semaphore slot."
        )
        if _pool_semaphore is not None:
            _pool_semaphore.release()
        raise


def release_db_connection(conn):
    """
    Return connection to the pool. Closed/broken connections are discarded so the
    pool doesn't hold dead sockets that exhaust the slot count.

    Always releases the semaphore in finally — even if putconn raises — so the
    slot is never permanently lost.
    """
    global db_pool, _pool_semaphore
    if conn is None:
        return
    try:
        is_dead = bool(getattr(conn, "closed", 0))
        if not is_dead:
            try:
                from psycopg2.extensions import TRANSACTION_STATUS_INERROR, TRANSACTION_STATUS_UNKNOWN
                tstatus = conn.get_transaction_status()
                if tstatus in (TRANSACTION_STATUS_INERROR, TRANSACTION_STATUS_UNKNOWN):
                    try:
                        conn.rollback()
                    except Exception:
                        is_dead = True
            except Exception:
                pass

        # Reset search_path so upload/schema operations can't poison the pool.
        # RESET rolls back to the server default (public) for the next caller.
        if not is_dead:
            try:
                cur = conn.cursor()
                cur.execute("RESET search_path")
                cur.close()
                conn.commit()
            except Exception:
                is_dead = True

        if db_pool:
            db_pool.putconn(conn, close=is_dead)
        else:
            conn.close()
    except Exception as e:
        logger.error(f"release_db_connection: Error returning connection - {e}")
        logger.error(traceback.format_exc())
        try:
            conn.close()
        except Exception:
            pass
    finally:
        # Unconditionally free the semaphore slot — even if putconn raised above
        if _pool_semaphore is not None:
            _pool_semaphore.release()


@contextmanager
def db_cursor(commit: bool = False, dict_rows: bool = False):
    """
    Context manager that acquires a pooled connection and yields a cursor,
    guaranteeing the connection is returned (or closed if broken) on every exit
    path — including exceptions raised inside the `with` block.

    Usage:
        with db_cursor() as cur:
            cur.execute("SELECT 1")
            row = cur.fetchone()

        with db_cursor(commit=True) as cur:
            cur.execute("INSERT ...", (...,))

        with db_cursor(dict_rows=True) as cur:
            cur.execute("SELECT a, b FROM t")
            for r in cur.fetchall():
                ...  # r["a"], r["b"]
    """
    conn = get_db_connection()
    cur = None
    try:
        cur = conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor if dict_rows else None
        )
        yield cur
        if commit:
            conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        if cur is not None:
            try:
                cur.close()
            except Exception:
                pass
        release_db_connection(conn)


class SchemaManager:
    """
    Responsible for extracting table definitions and constraints
    directly from the PostgreSQL information_schema.
    """
    def __init__(self, schema_name: str = 'legal_saas'):
        self.schema_name = schema_name

    def fetch_all_tables(self) -> List[str]:
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = %s
                AND table_type = 'BASE TABLE'
            """, (self.schema_name,))
            tables = [row[0] for row in cur.fetchall()]
            logger.info(f"Fetched {len(tables)} tables from schema {self.schema_name}")
            return tables
        except Exception as e:
            logger.error(f"Error fetching tables: {str(e)}")
            logger.error(traceback.format_exc())
            raise
        finally:
            cur.close()
            release_db_connection(conn)

    def fetch_table_ddl(self, table_name: str) -> str:
        """
        Constructs a representative CREATE TABLE statement for the LLM.
        """
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            # Fetch Columns
            cur.execute("""
                SELECT column_name, data_type, is_nullable
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = %s
                ORDER BY ordinal_position
            """, (self.schema_name, table_name))
            columns = cur.fetchall()

            # Fetch Constraints (simplified)
            cur.execute("""
                SELECT
                    tc.constraint_type,
                    kcu.column_name
                FROM
                    information_schema.table_constraints AS tc
                    JOIN information_schema.key_column_usage AS kcu
                      ON tc.constraint_name = kcu.constraint_name
                      AND tc.table_schema = kcu.table_schema
                WHERE tc.table_schema = %s AND tc.table_name = %s
                AND tc.constraint_type IN ('PRIMARY KEY', 'FOREIGN KEY')
            """, (self.schema_name, table_name))
            constraints = cur.fetchall()

            # Fetch Table Comment
            cur.execute("""
                SELECT obj_description(pgc.oid, 'pg_class')
                FROM pg_class pgc
                JOIN pg_namespace pgn ON pgc.relnamespace = pgn.oid
                WHERE pgn.nspname = %s AND pgc.relname = %s
            """, (self.schema_name, table_name))
            table_comment = cur.fetchone()
            table_desc = f" -- Description: {table_comment[0]}" if table_comment and table_comment[0] else ""

            ddl = f"CREATE TABLE {self.schema_name}.{table_name} ({table_desc}\n"
            lines = []
            for col in columns:
                line = f"  {col[0]} {col[1]}"
                if col[2] == 'NO':
                    line += " NOT NULL"
                lines.append(line)

            for con in constraints:
                lines.append(f"  -- {con[0]}: {con[1]}")

            ddl += ",\n".join(lines)
            ddl += "\n);"
            return ddl
        finally:
            cur.close()
            release_db_connection(conn)

    def fetch_table_columns(self, table_name: str) -> List[Dict]:
        """
        Fetches structured column data including comments, key status, and foreign key relations.
        """
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        try:
            cur.execute("""
                SELECT
                    cols.column_name as name,
                    cols.data_type as type,
                    cols.is_nullable = 'YES' as nullable,
                    cols.column_default as default_val,
                    (
                        SELECT pg_catalog.col_description(c.oid, cols.ordinal_position::int)
                        FROM pg_catalog.pg_class c
                        WHERE c.oid = (SELECT ('"' || cols.table_schema || '"."' || cols.table_name || '"')::regclass::oid)
                    ) as description,
                    EXISTS (
                        SELECT 1 FROM information_schema.key_column_usage kcu
                        JOIN information_schema.table_constraints tc ON kcu.constraint_name = tc.constraint_name
                        WHERE kcu.table_name = cols.table_name
                        AND kcu.column_name = cols.column_name
                        AND tc.constraint_type = 'PRIMARY KEY'
                        AND kcu.table_schema = cols.table_schema
                    ) as is_pk,
                    (
                        SELECT ccu.table_name
                        FROM information_schema.key_column_usage kcu
                        JOIN information_schema.table_constraints tc ON kcu.constraint_name = tc.constraint_name
                        JOIN information_schema.constraint_column_usage ccu ON ccu.constraint_name = tc.constraint_name
                        WHERE kcu.table_name = cols.table_name
                        AND kcu.column_name = cols.column_name
                        AND tc.constraint_type = 'FOREIGN KEY'
                        AND kcu.table_schema = cols.table_schema
                        LIMIT 1
                    ) as foreign_key_table,
                    (
                        SELECT ccu.column_name
                        FROM information_schema.key_column_usage kcu
                        JOIN information_schema.table_constraints tc ON kcu.constraint_name = tc.constraint_name
                        JOIN information_schema.constraint_column_usage ccu ON ccu.constraint_name = tc.constraint_name
                        WHERE kcu.table_name = cols.table_name
                        AND kcu.column_name = cols.column_name
                        AND tc.constraint_type = 'FOREIGN KEY'
                        AND kcu.table_schema = cols.table_schema
                        LIMIT 1
                    ) as foreign_key_column
                FROM information_schema.columns cols
                WHERE cols.table_schema = %s AND cols.table_name = %s
                ORDER BY cols.ordinal_position
            """, (self.schema_name, table_name))
            return cur.fetchall()
        finally:
            cur.close()
            release_db_connection(conn)

    def get_all_schema_docs(self) -> List[Dict]:
        """
        Returns a list of dictionaries with full JSON metadata for vector indexing.

        Uses a SINGLE pooled connection for the entire operation (one acquire/release
        regardless of how many tables exist). Previously this opened 3 connections per
        table (fetch_all_tables + fetch_table_ddl + fetch_table_columns + table-desc),
        which caused pool exhaustion during metadata sync on large schemas.
        """
        docs = []

        with db_cursor(dict_rows=False) as cur:
            # ── 1. table list ────────────────────────────────────────────────
            cur.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = %s AND table_type = 'BASE TABLE'
            """, (self.schema_name,))
            tables = [row[0] for row in cur.fetchall()]
            logger.info(f"get_all_schema_docs: {len(tables)} tables in schema '{self.schema_name}'")

            for table in tables:
                # ── 2. columns ───────────────────────────────────────────────
                cur.execute("""
                    SELECT column_name, data_type, is_nullable
                    FROM information_schema.columns
                    WHERE table_schema = %s AND table_name = %s
                    ORDER BY ordinal_position
                """, (self.schema_name, table))
                raw_cols = cur.fetchall()

                # ── 3. constraints ───────────────────────────────────────────
                cur.execute("""
                    SELECT tc.constraint_type, kcu.column_name
                    FROM information_schema.table_constraints AS tc
                    JOIN information_schema.key_column_usage AS kcu
                      ON tc.constraint_name = kcu.constraint_name
                     AND tc.table_schema    = kcu.table_schema
                    WHERE tc.table_schema = %s AND tc.table_name = %s
                      AND tc.constraint_type IN ('PRIMARY KEY', 'FOREIGN KEY')
                """, (self.schema_name, table))
                constraints = cur.fetchall()

                # ── 4. table comment ─────────────────────────────────────────
                cur.execute("""
                    SELECT obj_description(pgc.oid, 'pg_class')
                    FROM pg_class pgc
                    JOIN pg_namespace pgn ON pgc.relnamespace = pgn.oid
                    WHERE pgn.nspname = %s AND pgc.relname = %s
                """, (self.schema_name, table))
                row = cur.fetchone()
                table_desc = row[0] if row else None

                # ── 5. rich column metadata (FK refs, col comments, PK flag) ─
                cur.execute("""
                    SELECT
                        cols.column_name                                      AS name,
                        cols.data_type                                        AS type,
                        cols.is_nullable = 'YES'                              AS nullable,
                        cols.column_default                                   AS default_val,
                        (
                            SELECT pg_catalog.col_description(c.oid, cols.ordinal_position::int)
                            FROM pg_catalog.pg_class c
                            WHERE c.oid = (
                                SELECT ('"' || cols.table_schema || '"."' || cols.table_name || '"')::regclass::oid
                            )
                        )                                                     AS description,
                        EXISTS (
                            SELECT 1
                            FROM information_schema.key_column_usage kcu
                            JOIN information_schema.table_constraints tc
                              ON kcu.constraint_name = tc.constraint_name
                            WHERE kcu.table_name    = cols.table_name
                              AND kcu.column_name   = cols.column_name
                              AND tc.constraint_type = 'PRIMARY KEY'
                              AND kcu.table_schema  = cols.table_schema
                        )                                                     AS is_pk,
                        (
                            SELECT ccu.table_name
                            FROM information_schema.key_column_usage kcu
                            JOIN information_schema.table_constraints tc
                              ON kcu.constraint_name = tc.constraint_name
                            JOIN information_schema.constraint_column_usage ccu
                              ON ccu.constraint_name = tc.constraint_name
                            WHERE kcu.table_name    = cols.table_name
                              AND kcu.column_name   = cols.column_name
                              AND tc.constraint_type = 'FOREIGN KEY'
                              AND kcu.table_schema  = cols.table_schema
                            LIMIT 1
                        )                                                     AS foreign_key_table,
                        (
                            SELECT ccu.column_name
                            FROM information_schema.key_column_usage kcu
                            JOIN information_schema.table_constraints tc
                              ON kcu.constraint_name = tc.constraint_name
                            JOIN information_schema.constraint_column_usage ccu
                              ON ccu.constraint_name = tc.constraint_name
                            WHERE kcu.table_name    = cols.table_name
                              AND kcu.column_name   = cols.column_name
                              AND tc.constraint_type = 'FOREIGN KEY'
                              AND kcu.table_schema  = cols.table_schema
                            LIMIT 1
                        )                                                     AS foreign_key_column
                    FROM information_schema.columns cols
                    WHERE cols.table_schema = %s AND cols.table_name = %s
                    ORDER BY cols.ordinal_position
                """, (self.schema_name, table))
                rich_columns = [dict(zip(
                    ["name", "type", "nullable", "default_val", "description",
                     "is_pk", "foreign_key_table", "foreign_key_column"],
                    r
                )) for r in cur.fetchall()]

                # ── 6. build DDL string ──────────────────────────────────────
                desc_comment = f" -- Description: {table_desc}" if table_desc else ""
                ddl = f"CREATE TABLE {self.schema_name}.{table} ({desc_comment}\n"
                lines = []
                for col in raw_cols:
                    line = f"  {col[0]} {col[1]}"
                    if col[2] == 'NO':
                        line += " NOT NULL"
                    lines.append(line)
                for con in constraints:
                    lines.append(f"  -- {con[0]}: {con[1]}")
                ddl += ",\n".join(lines) + "\n);"

                # ── 7. assemble doc ──────────────────────────────────────────
                table_meta = {
                    "table_name": table,
                    "schema":     self.schema_name,
                    "description": table_desc,
                    "columns":    rich_columns,
                    "ddl":        ddl,
                }
                summary = f"Table: {table}. Description: {table_desc or 'No description'}. DDL: {ddl}"
                docs.append({
                    "id":   f"{self.schema_name}.{table}",
                    "text": summary,
                    "metadata": {
                        "table_name":    table,
                        "schema":        self.schema_name,
                        "ddl":           ddl,
                        "json_metadata": json.dumps(table_meta, default=str),
                    },
                })

        return docs
