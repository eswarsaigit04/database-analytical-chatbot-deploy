from utils.logger import logger
import traceback
from typing import List, Dict, Callable


class SQLExecutionTool:
    """
    Tool: Executes a SELECT SQL query against any registered database.

    Accepts connection factory callables so it works with any connection pool.
    Uses a generic row-as-dict approach that works across PostgreSQL, MySQL, and SQLite.

    Safety: Only SELECT queries are allowed.
    """

    def run(
        self,
        sql: str,
        get_conn: Callable,
        release_conn: Callable
    ) -> List[Dict]:
        """
        Args:
            sql:          The SQL SELECT query to execute.
            get_conn:     Callable that returns a DB connection.
            release_conn: Callable that returns the connection to the pool.

        Returns:
            List of row dicts.

        Raises:
            ValueError: If the SQL is not a SELECT statement.
            Exception:  Any database execution error.
        """
        import re
        # Clean up markdown code blocks if the LLM wrapped the SQL
        sql_clean = re.sub(r"^```(?:sql)?\s*", "", sql.strip(), flags=re.IGNORECASE | re.MULTILINE)
        sql_clean = re.sub(r"\s*```$", "", sql_clean, flags=re.MULTILINE).strip()

        # Normalize DD-MM-YYYY date literals to ISO YYYY-MM-DD for PostgreSQL compatibility.
        # Only converts when the day part is > 12 (unambiguous — cannot be a month).
        def _fix_date(m):
            d, mo, y = m.group(1), m.group(2), m.group(3)
            return f"'{y}-{mo}-{d}'" if int(d) > 12 else m.group(0)
        sql_clean = re.sub(r"'(\d{2})-(\d{2})-(\d{4})'", _fix_date, sql_clean)

        # Safety guard — only allow SELECT, WITH (CTEs), or SHOW
        sql_stripped = sql_clean.lstrip("(").strip()

        if not sql_stripped:
            raise ValueError("Empty SQL query — the model did not generate any SQL.")

        # Strip leading comments to ensure the check correctly identifies the first keyword
        sql_no_comments = re.sub(r'(?i)^\s*(--[^\n]*\n|/\*.*?\*/)\s*', '', sql_stripped, flags=re.DOTALL).strip()

        if not (sql_no_comments.lower().startswith("select") or
                sql_no_comments.lower().startswith("with") or
                sql_no_comments.lower().startswith("show")):
            raise ValueError(
                f"Only SELECT/WITH/SHOW queries are allowed. Got: {sql_no_comments[:80]}"
            )

        conn = get_conn()
        try:
            cur = conn.cursor()
            logger.debug(f"SQLExecutionTool: Executing SQL:\n{sql_clean}")
            cur.execute(sql_clean)

            # Generic dict conversion — works for psycopg2, mysql-connector, sqlite3
            if cur.description:
                cols = [desc[0] for desc in cur.description]
                rows = cur.fetchall()
                result = [dict(zip(cols, row)) for row in rows]
            else:
                result = []

            cur.close()
            logger.info(f"SQLExecutionTool: Query returned {len(result)} rows.")
            return result

        except Exception as e:
            logger.error(f"SQLExecutionTool: Execution error — {e}")
            logger.error(traceback.format_exc())
            raise

        finally:
            release_conn(conn)
