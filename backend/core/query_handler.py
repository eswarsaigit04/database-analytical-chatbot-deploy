import os
import psycopg2
import psycopg2.extras
import pandas as pd
from pathlib import Path
import traceback
from utils.logger import logger

from tools.code_executor import CodeExecutor


# ---------------------------------------------------------------------------
# DB Execution
# ---------------------------------------------------------------------------

def execute_query(sql: str, get_conn, release_conn):
    """
    Safely executes the generated SELECT query using the provided connection
    pool helpers.

    Args:
        sql:          The SQL string to execute.
        get_conn:     Callable that returns a DB connection from the pool.
        release_conn: Callable that returns the connection back to the pool.

    Returns:
        List of RealDictRow results.
    """
    if not sql.strip().lower().startswith("select"):
        raise ValueError("Only SELECT queries are allowed for safety.")

    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        logger.debug(f"Executing SQL: {sql}")
        cur.execute(sql)
        return cur.fetchall()
    except Exception as e:
        logger.error(f"SQL execution error: {str(e)}")
        logger.error(traceback.format_exc())
        raise
    finally:
        cur.close()
        release_conn(conn)


# ---------------------------------------------------------------------------
# Simple QA
# ---------------------------------------------------------------------------

def handle_simple_qa(query: str, sql: str, results: list, llm) -> dict:
    """
    Handles the SIMPLE_QA path: summarises raw DB results into natural language.

    Args:
        query:   Original user question.
        sql:     The SQL that was executed.
        results: Raw rows returned from the DB.
        llm:     LLMService instance.

    Returns:
        Response dict with answer, sql, data, and query_type.
    """
    answer = llm.summarize_results(query, results)
    return {
        "answer": answer,
        "sql": sql,
        "data": results,
        "query_type": "SIMPLE_QA",
    }


# ---------------------------------------------------------------------------
# Deep Analysis
# ---------------------------------------------------------------------------

def handle_deep_analysis(query: str, sql: str, results: list, llm) -> dict:
    """
    Handles the DEEP_ANALYSIS path: generates Python analysis code, executes it,
    and collects Plotly HTML charts.

    Args:
        query:   Original user question.
        sql:     The SQL that was executed.
        results: Raw rows returned from the DB.
        llm:     LLMService instance.

    Returns:
        Response dict with answer, sql, data, query_type, and visualizations
        (or an error key if code execution fails).
    """
    answer = llm.summarize_results(query, results)
    response = {
        "answer": answer,
        "sql": sql,
        "data": results,
        "query_type": "DEEP_ANALYSIS",
    }

    logger.info("Performing Deep Analysis via code execution...")

    # Session-scoped working directory
    session_id = f"session_{os.urandom(8).hex()}"
    working_dir = Path("user_data") / session_id
    working_dir.mkdir(parents=True, exist_ok=True)

    # Persist raw data to CSV
    df = pd.DataFrame(results)
    csv_path = working_dir / "raw_data.csv"
    df.to_csv(csv_path, index=False)

    # Build data summary for the LLM prompt
    data_sample = df.head(10).to_csv(index=False)
    dtypes = {str(k): str(v) for k, v in df.dtypes.items()}

    # Output directory for generated charts
    output_dir = working_dir / "charts"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Ask LLM to generate analysis + visualisation code
    analysis_code = llm.generate_analysis_code(
        query=query,
        csv_path=str(csv_path.resolve()),
        output_dir=str(output_dir.resolve()),
        data_sample=data_sample,
        dtypes=dtypes,
    )

    # Extract required packages and execute the script
    packages = llm.extract_packages(analysis_code)
    success, msg, stdout = CodeExecutor.execute(
        code=analysis_code,
        packages=packages,
        working_dir=str(working_dir),
    )

    if success:
        charts = [
            {
                "title": html_file.stem.replace("_", " ").title(),
                "path": str(html_file.resolve()),
            }
            for html_file in output_dir.glob("*.html")
        ]
        response["visualizations"] = charts
        logger.info(f"Deep Analysis completed. Generated {len(charts)} charts.")
    else:
        logger.error(f"Deep Analysis execution failed: {msg}")
        response["error"] = f"Analysis execution failed: {msg}"

    return response
