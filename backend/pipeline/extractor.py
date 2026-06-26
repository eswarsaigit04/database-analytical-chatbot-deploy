"""
pipeline/extractor.py
=====================
SchemaExtractor — extracts full table metadata from a user-registered database.

Collected per table:
  - Columns (name, type, nullable, is_pk, FK references)
  - Sample values (up to 5 per column)
  - Unique values for categorical columns (up to MAX_UNIQUE_VALUES_STORED)
  - Column stats by type:
      numeric   → min_value, max_value
      date/time → first_date, last_date
      categorical → distinct_count (+ unique_values list already stored)

Sequential extraction (not parallelized) to respect connection pool limits.
Parallel extraction with limited pool size (3) causes exhaustion; sequential is safer.
Uses pipeline/connection_manager for pooled connections.
"""

import traceback
from typing import List, Dict, Any, Optional

from utils.logger import logger
from pipeline.connection_manager import get_connection, release_connection
from storage.schema_setup import (
    build_table_metadata,
    build_column_metadata,
    MAX_CATEGORICAL_DISTINCT,
    MAX_UNIQUE_VALUES_STORED,
)

# Column type buckets used by _extract_column_stats
_NUMERIC_TYPES = {
    "bigint", "int", "integer", "smallint", "tinyint", "mediumint",
    "float", "double", "double precision", "real", "decimal", "numeric",
    "money", "number",
}
_DATE_TYPES = {
    "date", "datetime", "timestamp", "timestamp without time zone",
    "timestamp with time zone", "timestamptz",
}


class SchemaExtractor:
    """
    Handles deep extraction of schema metadata, sample rows, and categorical
    values from a user-registered database.

    Uses the connection pool registered under db_id in connection_manager.
    Supports: PostgreSQL, MySQL (stub), SQLite.
    """

    def __init__(self, db_id: str, db_type: str, org_id: str):
        self.db_id   = db_id
        self.db_type = db_type.lower()
        self.org_id  = org_id

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract_full_metadata(
        self,
        schema_name: str,
        table_names: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Runs the full extraction pipeline for all (or a subset of) tables.
        SEQUENTIAL extraction (not parallelized) to avoid exhausting the connection pool.
        With limited pool size (3 slots for shared DB), parallel extraction was causing
        cascading connection failures. Sequential extraction respects pool limits.

        Args:
            schema_name:  The DB schema to introspect.
            table_names:  If None, all tables in the schema are extracted.

        Returns:
            List of table metadata dicts (ready for LLM enrichment).
        """
        if not table_names:
            table_names = self._get_all_tables(schema_name)

        logger.info(
            f"SchemaExtractor: Extracting {len(table_names)} tables sequentially "
            f"from schema='{schema_name}' for db_id='{self.db_id}' "
            f"(pool_size=3, sequential to avoid exhaustion)"
        )

        def process_table(table: str) -> Dict:
            conn = get_connection(self.db_id)
            try:
                meta = build_table_metadata(
                    table_name=table,
                    org_id=self.org_id,
                    db_id=self.db_id,
                    db_type=self.db_type,
                    schema_name=schema_name,
                )
                meta["columns"] = self._extract_columns(schema_name, table, conn)
                if not meta["columns"]:
                    logger.warning(f"SchemaExtractor: Table {schema_name}.{table} contains zero columns.")
    
                # Table-level: total row count (used for uniqueness-ratio and L0 gates)
                meta["total_rows"] = self._extract_total_rows(schema_name, table, conn)

                for col in meta["columns"]:
                    col["sample_values"] = self._extract_sample_values(
                        schema_name, table, col["name"], conn=conn
                    )
                    if col["is_categorical"]:
                        distinct_count, unique_vals, null_count = self._extract_unique_values(
                            schema_name, table, col["name"], conn=conn
                        )
                        col["distinct_count"] = distinct_count
                        col["unique_values"]  = unique_vals
                        col["null_count"]     = null_count
                        # Still pull numeric/date stats if the column happens to be typed that way
                        extra = self._extract_column_stats(
                            schema_name, table, col["name"], col["type"], conn=conn
                        )
                        extra.pop("distinct_count", None)  # don't overwrite what _extract_unique_values already set
                        extra.pop("null_count", None)
                        col.update(extra)
                    else:
                        col.update(self._extract_column_stats(
                            schema_name, table, col["name"], col["type"], conn=conn
                        ))
    
                # Reshape column-level stats into the table-level blocks that
                # dashboard_agent._format_schema_for_prompt() reads directly.
                meta["column_stats"]       = {}
                meta["temporal_coverage"]  = {}
                for col in meta["columns"]:
                    cname = col["name"]
                    if "min_value" in col or "max_value" in col:
                        meta["column_stats"][cname] = {
                            "min_val":      col.get("min_value"),
                            "max_val":      col.get("max_value"),
                            "cardinality":  col.get("distinct_count"),
                            "null_count":   col.get("null_count"),
                        }
                    if "first_date" in col or "last_date" in col:
                        meta["temporal_coverage"][cname] = {
                            "min_date":   col.get("first_date"),
                            "max_date":   col.get("last_date"),
                            "cardinality": col.get("distinct_count"),
                            "null_count":  col.get("null_count"),
                        }
                    if col.get("is_categorical") and "distinct_count" in col:
                        entry = meta["column_stats"].setdefault(cname, {})
                        entry["cardinality"]     = col["distinct_count"]
                        entry["distinct_values"] = col.get("unique_values", [])
                        entry["null_count"]      = col.get("null_count")
    
                return meta
            finally:
                release_connection(self.db_id, conn)

        # Process tables SEQUENTIALLY (not in parallel) to respect pool limits.
        # With pool size=3, parallel extraction with max_workers=2 causes exhaustion.
        # Sequential processing takes slightly longer but avoids cascading failures.
        results = []
        for idx, table_name in enumerate(table_names, 1):
            try:
                logger.info(f"SchemaExtractor: Processing {idx}/{len(table_names)} — {schema_name}.{table_name}")
                result = process_table(table_name)
                results.append(result)
            except Exception as e:
                logger.error(
                    f"SchemaExtractor: Error processing table '{table_name}' — {e}"
                )
                logger.error(traceback.format_exc())

        logger.info(f"SchemaExtractor: Extracted {len(results)}/{len(table_names)} tables successfully.")
        return results

    # ------------------------------------------------------------------
    # Private helpers — connections opened/closed per call for thread safety
    # ------------------------------------------------------------------

    def _get_all_tables(self, schema: str) -> List[str]:
        conn = get_connection(self.db_id)
        try:
            cur = conn.cursor()
            if self.db_type == "postgresql":
                cur.execute("""
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = %s
                      AND table_type = 'BASE TABLE'
                    ORDER BY table_name
                """, (schema,))
                return [row[0] for row in cur.fetchall()]
            elif self.db_type == "mysql":
                cur.execute(f"SHOW TABLES IN {schema};")
                return [row[0] for row in cur.fetchall()]
            elif self.db_type == "sqlite":
                cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
                return [row[0] for row in cur.fetchall()]
            return []
        finally:
            cur.close()
            release_connection(self.db_id, conn)

    def _extract_columns(self, schema: str, table: str, conn) -> List[Dict]:
        cur = None
        try:
            cur = conn.cursor()
            if self.db_type == "postgresql":
                cur.execute("SET statement_timeout = '10s'")
                cur.execute("""
                    SELECT
                        cols.column_name,
                        cols.data_type,
                        (cols.is_nullable = 'YES') AS nullable,
                        EXISTS (
                            SELECT 1
                            FROM information_schema.key_column_usage kcu
                            JOIN information_schema.table_constraints tc
                              ON kcu.constraint_name = tc.constraint_name
                             AND kcu.table_schema    = tc.table_schema
                            WHERE kcu.table_schema  = cols.table_schema
                              AND kcu.table_name    = cols.table_name
                              AND kcu.column_name   = cols.column_name
                              AND tc.constraint_type = 'PRIMARY KEY'
                        ) AS is_pk,
                        (
                            SELECT ccu.table_name
                            FROM information_schema.key_column_usage kcu2
                            JOIN information_schema.table_constraints tc2
                              ON kcu2.constraint_name = tc2.constraint_name
                             AND kcu2.table_schema    = tc2.table_schema
                            JOIN information_schema.constraint_column_usage ccu
                              ON ccu.constraint_name = tc2.constraint_name
                            WHERE kcu2.table_schema  = cols.table_schema
                              AND kcu2.table_name    = cols.table_name
                              AND kcu2.column_name   = cols.column_name
                              AND tc2.constraint_type = 'FOREIGN KEY'
                            LIMIT 1
                        ) AS fk_table,
                        (
                            SELECT ccu.column_name
                            FROM information_schema.key_column_usage kcu2
                            JOIN information_schema.table_constraints tc2
                              ON kcu2.constraint_name = tc2.constraint_name
                             AND kcu2.table_schema    = tc2.table_schema
                            JOIN information_schema.constraint_column_usage ccu
                              ON ccu.constraint_name = tc2.constraint_name
                            WHERE kcu2.table_schema  = cols.table_schema
                              AND kcu2.table_name    = cols.table_name
                              AND kcu2.column_name   = cols.column_name
                              AND tc2.constraint_type = 'FOREIGN KEY'
                            LIMIT 1
                        ) AS fk_column
                    FROM information_schema.columns cols
                    WHERE cols.table_schema = %s
                      AND cols.table_name   = %s
                    ORDER BY cols.ordinal_position
                """, (schema, table))
                rows = cur.fetchall()
                return [
                    build_column_metadata(
                        name=r[0], data_type=r[1], nullable=bool(r[2]),
                        is_pk=bool(r[3]), fk_table=r[4], fk_column=r[5]
                    )
                    for r in rows
                ]
            elif self.db_type == "mysql":
                cur.execute("""
                    SELECT
                        COLUMN_NAME,
                        DATA_TYPE,
                        (IS_NULLABLE = 'YES') AS nullable,
                        (COLUMN_KEY = 'PRI') AS is_pk
                    FROM information_schema.columns
                    WHERE TABLE_SCHEMA = %s
                      AND TABLE_NAME = %s
                    ORDER BY ORDINAL_POSITION
                """, (schema, table))
                rows = cur.fetchall()
                return [
                    build_column_metadata(
                        name=r[0], data_type=r[1], nullable=bool(r[2]),
                        is_pk=bool(r[3]), fk_table=None, fk_column=None
                    )
                    for r in rows
                ]
            elif self.db_type == "sqlite":
                cur.execute(f"PRAGMA table_info({table})")
                rows = cur.fetchall()
                return [
                    build_column_metadata(
                        name=r[1], data_type=r[2], nullable=(r[3] == 0),
                        is_pk=bool(r[5])
                    )
                    for r in rows
                ]
            return []
        except Exception as e:
            logger.error(f"SchemaExtractor: _extract_columns error for {table} — {e}")
            return []
        finally:
            if cur:
                cur.close()

    def _extract_total_rows(self, schema: str, table: str, conn) -> int:
        """Returns COUNT(*) for the table. Used for uniqueness-ratio and L0 row-count gate."""
        cur = None
        try:
            cur = conn.cursor()
            if self.db_type == "postgresql":
                cur.execute("SET statement_timeout = '10s'")
            if self.db_type == "sqlite":
                q = f'SELECT COUNT(*) FROM "{table}"'
            else:
                q = f'SELECT COUNT(*) FROM "{schema}"."{table}"'
            cur.execute(q)
            return int(cur.fetchone()[0])
        except Exception as e:
            logger.warning(f"SchemaExtractor: Could not fetch total_rows for {table} — {e}")
            return 0
        finally:
            if cur:
                cur.close()

    def _extract_sample_values(
        self, schema: str, table: str, column: str, conn, limit: int = 5
    ) -> List[str]:
        cur = None
        try:
            cur = conn.cursor()
            if self.db_type == "postgresql":
                cur.execute("SET statement_timeout = '10s'")
            if self.db_type == "sqlite":
                q = f'SELECT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL LIMIT {limit}'
            else:
                q = (
                    f'SELECT "{column}" FROM "{schema}"."{table}" '
                    f'WHERE "{column}" IS NOT NULL LIMIT {limit}'
                )
            cur.execute(q)
            return [str(r[0]) for r in cur.fetchall()]
        except Exception as e:
            logger.warning(
                f"SchemaExtractor: Could not fetch sample values for "
                f"{table}.{column} — {e}"
            )
            return []
        finally:
            if cur:
                cur.close()

    def _extract_unique_values(
        self, schema: str, table: str, column: str, conn
    ):
        """Returns (distinct_count, unique_values_list, null_count).
        Fetches distinct_count and null_count in a single query.
        """
        cur = None
        try:
            cur = conn.cursor()
            if self.db_type == "postgresql":
                cur.execute("SET statement_timeout = '10s'")
            if self.db_type == "sqlite":
                count_q = (
                    f'SELECT COUNT(DISTINCT "{column}"), '
                    f'COUNT(*) - COUNT("{column}") '
                    f'FROM "{table}"'
                )
            else:
                count_q = (
                    f'SELECT COUNT(DISTINCT "{column}"), '
                    f'COUNT(*) - COUNT("{column}") '
                    f'FROM "{schema}"."{table}"'
                )
            cur.execute(count_q)
            row = cur.fetchone()
            count      = int(row[0])
            null_count = int(row[1])

            if count > MAX_CATEGORICAL_DISTINCT:
                return count, [], null_count

            if self.db_type == "sqlite":
                q = (
                    f'SELECT DISTINCT "{column}" FROM "{table}" '
                    f'WHERE "{column}" IS NOT NULL '
                    f'LIMIT {MAX_UNIQUE_VALUES_STORED}'
                )
            else:
                q = (
                    f'SELECT DISTINCT "{column}" FROM "{schema}"."{table}" '
                    f'WHERE "{column}" IS NOT NULL '
                    f'LIMIT {MAX_UNIQUE_VALUES_STORED}'
                )
            cur.execute(q)
            return count, [str(r[0]) for r in cur.fetchall()], null_count
        except Exception as e:
            logger.warning(
                f"SchemaExtractor: Could not fetch unique values for "
                f"{table}.{column} — {e}"
            )
            return 0, [], 0
        finally:
            if cur:
                cur.close()

    def _extract_column_stats(
        self, schema: str, table: str, column: str, col_type: str, conn
    ) -> Dict[str, Any]:
        """
        Returns type-appropriate stats for a column.
        All branches now include distinct_count and null_count.

          numeric   → { min_value, max_value, distinct_count, null_count }
          date/time → { first_date, last_date, distinct_count, null_count }
          other     → { distinct_count, null_count }
        """
        base_type = str(col_type).lower().split("(")[0].strip()
        tbl_ref = f'"{table}"' if self.db_type == "sqlite" else f'"{schema}"."{table}"'
        cur = None
        try:
            cur = conn.cursor()
            if self.db_type == "postgresql":
                cur.execute("SET statement_timeout = '10s'")

            if base_type in _NUMERIC_TYPES:
                q = (
                    f'SELECT MIN("{column}"), MAX("{column}"), '
                    f'COUNT(DISTINCT "{column}"), COUNT(*) - COUNT("{column}") '
                    f'FROM {tbl_ref}'
                )
                cur.execute(q)
                row = cur.fetchone()
                if row and row[0] is not None:
                    return {
                        "min_value":      str(row[0]),
                        "max_value":      str(row[1]),
                        "distinct_count": int(row[2]),
                        "null_count":     int(row[3]),
                    }
                return {"distinct_count": int(row[2]) if row else 0,
                        "null_count":     int(row[3]) if row else 0}

            elif base_type in _DATE_TYPES:
                q = (
                    f'SELECT MIN("{column}"), MAX("{column}"), '
                    f'COUNT(DISTINCT "{column}"), COUNT(*) - COUNT("{column}") '
                    f'FROM {tbl_ref}'
                )
                cur.execute(q)
                row = cur.fetchone()
                if row and row[0] is not None:
                    return {
                        "first_date":     str(row[0]),
                        "last_date":      str(row[1]),
                        "distinct_count": int(row[2]),
                        "null_count":     int(row[3]),
                    }
                return {"distinct_count": int(row[2]) if row else 0,
                        "null_count":     int(row[3]) if row else 0}

            else:
                # text / other non-categorical columns not handled by _extract_unique_values
                q = (
                    f'SELECT COUNT(DISTINCT "{column}"), COUNT(*) - COUNT("{column}") '
                    f'FROM {tbl_ref}'
                )
                cur.execute(q)
                row = cur.fetchone()
                return {
                    "distinct_count": int(row[0]) if row else 0,
                    "null_count":     int(row[1]) if row else 0,
                }

        except Exception as e:
            logger.warning(
                f"SchemaExtractor: Could not fetch stats for "
                f"{table}.{column} — {e}"
            )
            return {}
        finally:
            if cur:
                cur.close()
