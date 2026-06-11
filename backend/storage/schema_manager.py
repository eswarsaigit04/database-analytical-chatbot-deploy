import psycopg2
import os
import json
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
load_dotenv()


db_pool = None

def init_db_pool():
    global db_pool
    try:
        if db_pool is None:
            db_url = os.getenv('DATABASE_URL')
            if not db_url:
                raise Exception("DATABASE_URL not found in environment variables")

            min_conn = int(os.getenv("DB_POOL_MIN", "2"))
            max_conn = int(os.getenv("DB_POOL_MAX", "20"))
            db_pool = pool.ThreadedConnectionPool(min_conn, max_conn, db_url)
            logger.info(
                f"init_db_pool: Database connection pool initialized "
                f"with minconn={min_conn}, maxconn={max_conn}."
            )
    except Exception as e:
        logger.error(f"init_db_pool: Failed to initialize pool - {e}")
        logger.error(traceback.format_exc())
        return e
        # Keep db_pool as None, fallback logic in get_db_connection will handle it


def get_db_connection():
    """
    Fetch a connection from the pool. If pool doesn't exist, fall back to new connection.
    """
    global db_pool
    try:
        # Initialize pool on first access if not already done
        if db_pool is None:
            init_db_pool()

        if db_pool:
            return db_pool.getconn()
        else:
            # Fallback for environments where pool fails
            logger.warning("get_db_connection: Falling back to direct connection")
            return psycopg2.connect(os.getenv('DATABASE_URL'))
    except Exception as e:
        logger.error(f"get_db_connection: Failed to obtain connection - {e}")
        logger.error(traceback.format_exc())
        raise


def release_db_connection(conn):
    """
    Return connection to the pool. If no pool exists, close it normally.
    """
    global db_pool
    try:
        if conn is None:
            return

        if db_pool:
            db_pool.putconn(conn)
        else:
            conn.close()
    except Exception as e:
        logger.error(f"release_db_connection: Error returning connection - {e}")
        logger.error(traceback.format_exc())
        # Final safety: try closing if putconn fails
        try:
            if conn:
                conn.close()
        except:
            pass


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
        """
        tables = self.fetch_all_tables()
        docs = []
        for table in tables:
            ddl = self.fetch_table_ddl(table)
            columns = self.fetch_table_columns(table)

            # Fetch table description separately
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("""
                SELECT obj_description(pgc.oid, 'pg_class')
                FROM pg_class pgc
                JOIN pg_namespace pgn ON pgc.relnamespace = pgn.oid
                WHERE pgn.nspname = %s AND pgc.relname = %s
            """, (self.schema_name, table))
            row = cur.fetchone()
            table_desc = row[0] if row else None
            cur.close()
            release_db_connection(conn)

            # Construct full metadata object
            table_meta = {
                "table_name": table,
                "schema": self.schema_name,
                "description": table_desc,
                "columns": columns,
                "ddl": ddl
            }

            # Create a searchable summary that includes the description for better RAG hits
            summary = f"Table: {table}. Description: {table_desc or 'No description'}. DDL: {ddl}"
            docs.append({
                "id": f"{self.schema_name}.{table}",
                "text": summary,
                "metadata": {
                    "table_name": table,
                    "schema": self.schema_name,
                    "ddl": ddl,
                    "json_metadata": json.dumps(table_meta, default=str)
                }
            })
        return docs
