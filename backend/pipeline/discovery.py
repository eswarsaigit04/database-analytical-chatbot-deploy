"""
pipeline/discovery.py
=====================
Lightweight schema + table discovery for user-registered databases.
Used to list available schemas and tables during registration and smart sync.
"""

import re
from typing import List, Dict, Tuple
import traceback
from utils.logger import logger
from pipeline.connection_manager import get_connection, release_connection


# Ordered most-specific → least-specific so compound hostnames resolve correctly.
_HOST_PROVIDER_RULES: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"aivencloud",                              re.I), "Aiven"),
    (re.compile(r"\.rds\.amazonaws\.com|\.amazonaws\.com",  re.I), "AWS RDS"),
    (re.compile(r"\.azure\.com|\.database\.windows\.net",   re.I), "Azure"),
    (re.compile(r"supabase\.(co|io|com)",                   re.I), "Supabase"),
    (re.compile(r"neon\.tech",                              re.I), "Neon"),
    (re.compile(r"planetscale\.com",                        re.I), "PlanetScale"),
    (re.compile(r"railway\.app",                            re.I), "Railway"),
    (re.compile(r"render\.com",                             re.I), "Render"),
    (re.compile(r"\.fly\.io|\.flycast",                     re.I), "Fly.io"),
    (re.compile(r"heroku",                                  re.I), "Heroku"),
    (re.compile(r"cockroachlabs\.cloud|cockroachdb",        re.I), "CockroachDB"),
    (re.compile(r"\.db\.ondigitalocean\.com|digitalocean",  re.I), "DigitalOcean"),
    (re.compile(r"cloudsql|sql\.googleapis\.com",           re.I), "Google Cloud SQL"),
    (re.compile(r"tidbcloud\.com",                          re.I), "TiDB Cloud"),
    (re.compile(r"turso\.(io|tech)",                        re.I), "Turso"),
    (re.compile(r"xata\.(sh|io)",                           re.I), "Xata"),
    (re.compile(r"elephantsql\.com",                        re.I), "ElephantSQL"),
    (re.compile(r"^localhost$|^127\.\d+\.\d+\.\d+$|^::1$",  re.I), "Local"),
    (re.compile(r"^10\.\d+\.\d+\.\d+$"),                          "Self-hosted"),
    (re.compile(r"^172\.(1[6-9]|2\d|3[01])\.\d+\.\d+$"),         "Self-hosted"),
    (re.compile(r"^192\.168\.\d+\.\d+$"),                         "Self-hosted"),
]


def _provider_from_host(host: str) -> str:
    if not host:
        return "Self-hosted"
    for pattern, name in _HOST_PROVIDER_RULES:
        if pattern.search(host):
            return name
    return "Self-hosted"


def detect_provider(cur, db_type: str, host: str) -> str:
    """
    Identifies the hosting provider using a combination of live SQL introspection
    and hostname pattern matching. Called while a connection is already open so
    there is no extra round-trip cost.

    SQL fingerprints:
      - PostgreSQL: checks pg_extension for provider-injected extensions
          neon                  → Neon
          supabase_vault / pg_graphql → Supabase
      - MySQL: checks @@version_comment
          contains 'vitess'     → PlanetScale

    Everything else (Render, Aiven, AWS RDS, Railway …) runs stock engines with
    no internal marker, so hostname pattern matching is the authoritative path.
    """
    try:
        if db_type == "postgresql":
            cur.execute("""
                SELECT extname FROM pg_extension
                WHERE extname IN ('neon', 'supabase_vault', 'pg_graphql', 'pgsodium')
            """)
            extensions = {row[0] for row in cur.fetchall()}
            if "neon" in extensions:
                return "Neon"
            if extensions & {"supabase_vault", "pg_graphql", "pgsodium"}:
                return "Supabase"

        elif db_type == "mysql":
            cur.execute("SELECT @@version_comment")
            row = cur.fetchone()
            if row:
                comment = (row[0] or "").lower()
                if "vitess" in comment or "planetscale" in comment:
                    return "PlanetScale"

    except Exception as exc:
        logger.warning(f"detect_provider: SQL introspection failed ({exc}), falling back to hostname")

    return _provider_from_host(host)


def _direct_connect(db_config: Dict):
    """
    Creates a one-off direct connection from a raw credentials dict.
    Used before a DB is registered in the connection pool.

    Args:
        db_config: Dict with keys: db_type, host, port, database_name,
                   username, password, ssl_mode (bool)

    Returns:
        A live DB connection.
    """
    db_type = db_config.get("db_type", "").lower()

    if db_type == "postgresql":
        import psycopg2
        ssl = "require" if db_config.get("ssl_mode", True) else "disable"
        conn_str = (
            f"host={db_config['host']} port={db_config['port']} "
            f"dbname={db_config['database_name']} "
            f"user={db_config['username']} password={db_config['password']} "
            f"sslmode={ssl}"
        )
        return psycopg2.connect(conn_str)

    elif db_type == "mysql":
        import mysql.connector
        return mysql.connector.connect(
            host=db_config["host"],
            port=int(db_config["port"]),
            database=db_config["database_name"],
            user=db_config["username"],
            password=db_config["password"],
        )

    elif db_type == "sqlite":
        import sqlite3
        return sqlite3.connect(db_config["database_name"])

    else:
        raise ValueError(f"Unsupported db_type: '{db_type}'")


def fetch_available_schemas_direct(db_config: Dict) -> Dict:
    """
    Returns available schemas AND the detected hosting provider using raw
    credentials — no registration required. Called by /api/db/get-schemas so
    the wizard can show the provider before the user completes registration.

    Args:
        db_config: Dict with db_type, host, port, database_name,
                   username, password, ssl_mode.

    Returns:
        { "schemas": [...], "provider": "Render" }
    """
    db_type = db_config.get("db_type", "").lower()
    host    = db_config.get("host", "")
    conn = None
    try:
        conn = _direct_connect(db_config)
        cur = conn.cursor()

        if db_type == "postgresql":
            cur.execute("""
                SELECT schema_name
                FROM information_schema.schemata
                WHERE schema_name NOT IN ('information_schema', 'pg_catalog')
                  AND schema_name NOT LIKE 'pg_toast%'
                ORDER BY schema_name
            """)
        elif db_type == "mysql":
            cur.execute("SHOW SCHEMAS;")
        else:
            cur.close()
            return {"schemas": ["main"], "provider": _provider_from_host(host)}

        schemas  = [row[0] for row in cur.fetchall()]
        provider = detect_provider(cur, db_type, host)
        cur.close()

        logger.info(
            f"Discovery (direct): {len(schemas)} schemas, provider='{provider}' "
            f"in {host or 'sqlite'}"
        )
        return {"schemas": schemas, "provider": provider}

    except Exception as e:
        logger.error(f"Discovery: fetch_available_schemas_direct error — {e}")
        logger.error(traceback.format_exc())
        raise
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


def fetch_available_schemas(db_id: str, db_type: str) -> List[str]:
    """
    Returns a list of user-defined schemas in the registered database.
    Excludes system schemas (information_schema, pg_catalog, etc.).

    Args:
        db_id:   Registered database identifier.
        db_type: "postgresql" | "mysql" | "sqlite"

    Returns:
        List of schema name strings.
    """
    conn = None
    try:
        conn = get_connection(db_id)
        cur = conn.cursor()

        if db_type == "postgresql":
            cur.execute("""
                SELECT schema_name
                FROM information_schema.schemata
                WHERE schema_name NOT IN ('information_schema', 'pg_catalog')
                  AND schema_name NOT LIKE 'pg_toast%'
                ORDER BY schema_name
            """)
        elif db_type == "mysql":
            cur.execute("SHOW SCHEMAS;")
        else:
            # SQLite has a single implicit schema
            return ["main"]

        schemas = [row[0] for row in cur.fetchall()]
        cur.close()
        logger.info(f"Discovery: Found {len(schemas)} schemas in db_id='{db_id}'")
        return schemas

    except Exception as e:
        logger.error(f"Discovery: fetch_available_schemas error — {e}")
        logger.error(traceback.format_exc())
        raise
    finally:
        if conn:
            release_connection(db_id, conn)


def fetch_tables_in_schema(db_id: str, db_type: str, schema_name: str) -> List[str]:
    """
    Returns all BASE TABLE names in the given schema.

    Args:
        db_id:       Registered database identifier.
        db_type:     "postgresql" | "mysql" | "sqlite"
        schema_name: The schema/namespace to introspect.

    Returns:
        List of table name strings.
    """
    conn = None
    try:
        conn = get_connection(db_id)
        cur = conn.cursor()

        if db_type == "postgresql":
            cur.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = %s
                  AND table_type = 'BASE TABLE'
                ORDER BY table_name
            """, (schema_name,))
        elif db_type == "mysql":
            cur.execute(f"SHOW TABLES IN {schema_name};")
        else:
            cur.execute("SELECT name FROM sqlite_master WHERE type='table';")

        tables = [row[0] for row in cur.fetchall()]
        cur.close()
        logger.info(f"Discovery: Found {len(tables)} tables in schema='{schema_name}' for db_id='{db_id}'")
        return tables

    except Exception as e:
        logger.error(f"Discovery: fetch_tables_in_schema error — {e}")
        logger.error(traceback.format_exc())
        raise
    finally:
        if conn:
            release_connection(db_id, conn)
