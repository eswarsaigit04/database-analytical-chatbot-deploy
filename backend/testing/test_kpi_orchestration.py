import os
import sys
import uuid
import json

# Set up paths so we can import backend packages
_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))

from core.orchestrator import Orchestrator
from pipeline.connection_manager import get_connection, release_connection


def test_kpi_orchestration():
    # Use the Medical Appointments database info
    db_id = "b3300ce1-2e34-4fac-a800-c10d12b214c1"
    org_id = "org1-a3af7e"
    user_id = "5b0f95cd-c6bd-465e-9018-3c2ef09a3aec"
    db_type = "postgresql"
    schema_name = "upl_org1_a3af7e_medical_appointments_db"

    def get_conn_wrapper():
        return get_connection(db_id)

    def release_conn_wrapper(conn):
        release_connection(db_id, conn)

    # Setup orchestrator
    orchestrator = Orchestrator(
        get_conn=get_conn_wrapper,
        release_conn=release_conn_wrapper
    )
    
    # Ensure schema is indexed in VectorStore
    schema_path = os.path.join(_BACKEND_ROOT, "pipeline", "schema_data", org_id, f"{db_id}_desc.json")
    if os.path.exists(schema_path):
        print(f"[*] Loading schema from {schema_path} and indexing in vector store...")
        with open(schema_path, "r", encoding="utf-8") as f:
            enriched_tables = json.load(f)
        orchestrator.vector_store.index_schemas(
            enriched_tables,
            org_id=org_id,
            db_id=db_id
        )
        print("[*] Successfully indexed schema.")
    else:
        print(f"[!] Schema descriptor file not found at {schema_path}")

    # Invalidate semantic cache for testing
    orchestrator.cache.invalidate(org_id=org_id, db_id=db_id)
    print("[*] Invalidated semantic cache for test database.")
    
    session_id = f"test_session_{uuid.uuid4().hex[:8]}"

    print("\n--- Sending KPI SIMPLE_QA Query ---")
    query = "What is the total number of appointments?"
    print(f"User: {query}")

    result = orchestrator.handle(
        query=query,
        user_id=user_id,
        org_id=org_id,
        db_id=db_id,
        db_type=db_type,
        schema_name=schema_name,
        session_id=session_id
    )

    print(f"Response Query Type: {result.get('query_type')}")
    print(f"Response Markdown Type: {result.get('markdown_type')}")
    print(f"Assistant:\n{result.get('answer')}")
    print(f"Generated SQL:\n{result.get('sql')}")
    
    # Assertions
    assert result.get("query_type") in ("SIMPLE_QA", "ANALYSIS"), f"Expected query_type to be 'SIMPLE_QA' or 'ANALYSIS', got '{result.get('query_type')}'"
    assert result.get("markdown_type") == "type8_kpi_card", f"Expected markdown_type to be 'type8_kpi_card', got '{result.get('markdown_type')}'"
    assert result.get("sql") is not None, "Expected SQL to be generated"
    
    answer = result.get("answer")
    assert len(answer.strip()) > 50, "Expected a substantial answer"
    assert "```kpi_card" in answer, "Expected answer to contain the kpi_card fenced block"
    
    # Verify the JSON block
    block_start = answer.find("```kpi_card") + len("```kpi_card")
    block_end = answer.find("```", block_start)
    assert block_end != -1
    
    json_str = answer[block_start:block_end].strip()
    kpi_data = json.loads(json_str)
    
    assert "title" in kpi_data
    assert "value" in kpi_data
    assert "period" in kpi_data
    assert "change" in kpi_data
    assert "insight" in kpi_data
    assert "icon" in kpi_data
    
    # Assert that the value represents a formatted number (e.g. 110,527 or similar)
    val = kpi_data["value"]
    assert isinstance(val, str), f"Expected value to be a formatted string, got {type(val)}"
    
    # Strip commas and assert greater than 0
    numeric_val = int(val.replace(",", ""))
    assert numeric_val > 0, f"Expected total appointments count to be greater than 0, got {numeric_val}"
    
    print("\n[+] SUCCESS: KPI response orchestration validated successfully!")


if __name__ == "__main__":
    test_kpi_orchestration()
