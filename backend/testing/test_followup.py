import os
import sys
import uuid

# Set up paths so we can import backend packages
_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))

from core.orchestrator import Orchestrator
from pipeline.connection_manager import get_connection, release_connection

def test_followup_flow():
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
    
    # Invalidate semantic cache for testing
    orchestrator.cache.invalidate(org_id=org_id, db_id=db_id)
    print("[*] Invalidated semantic cache for test database.")
    
    session_id = f"test_session_{uuid.uuid4().hex[:8]}"

    print("\n--- TURN 1: Sending ambiguous query ---")
    query_1 = "Show the age distribution of patients with diseases across different age groups"
    print(f"User: {query_1}")

    result_1 = orchestrator.handle(
        query=query_1,
        user_id=user_id,
        org_id=org_id,
        db_id=db_id,
        db_type=db_type,
        schema_name=schema_name,
        session_id=session_id
    )

    print(f"Response Query Type: {result_1.get('query_type')}")
    print(f"Assistant: {result_1.get('answer')}")

    assert result_1.get("query_type") == "FOLLOW_UP", "Expected query_type to be 'FOLLOW_UP'"
    assert any(disease.lower() in result_1.get("answer").lower() for disease in ["Hypertension", "Diabetes", "Alcoholism"]), "Expected options in followup question"

    print("\n--- TURN 2: Responding to followup ---")
    query_2 = "Hypertension"
    print(f"User: {query_2}")

    result_2 = orchestrator.handle(
        query=query_2,
        user_id=user_id,
        org_id=org_id,
        db_id=db_id,
        db_type=db_type,
        schema_name=schema_name,
        session_id=session_id
    )

    print(f"Response Query Type: {result_2.get('query_type')}")
    print(f"Assistant Answer Length: {len(result_2.get('answer', ''))} characters")
    print(f"Generated SQL:\n{result_2.get('sql')}")

    assert result_2.get("query_type") != "FOLLOW_UP", "Turn 2 should not result in another follow-up"
    assert result_2.get("sql") is not None, "Expected SQL to be generated"
    assert "hipertension" in result_2.get("sql").lower(), "Expected generated SQL to target hypertension"

    print("\n[+] SUCCESS: FollowUpAgent multi-turn flow validated successfully!")

if __name__ == "__main__":
    test_followup_flow()
