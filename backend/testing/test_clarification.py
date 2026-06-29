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

from agents.response_types.clarification_response_agent import ClarificationResponseAgent
from core.orchestrator import Orchestrator

def test_clarification_agent_unit():
    print("\n==================================================")
    print("RUNNING CLARIFICATION RESPONSE AGENT UNIT TEST")
    print("==================================================")
    
    agent = ClarificationResponseAgent()
    query = "Show performance"
    
    mock_schema = [
        {
            "table_name": "store_sales",
            "columns": [
                {"name": "store_id", "type": "integer", "description": "Unique store identifier"},
                {"name": "weekly_revenue", "type": "numeric", "description": "Weekly sales revenue"},
                {"name": "manager_name", "type": "varchar", "description": "Store manager's name"}
            ]
        }
    ]
    
    print(f"[*] Running agent.run for query: '{query}'")
    answer = agent.run(
        query=query,
        retrieved_schemas=mock_schema,
        reason="The query is too vague and lacks specific metrics or entities."
    )
    
    print("\n--- AGENT ANSWER ---")
    print(answer)
    print("--------------------\n")
    
    assert isinstance(answer, str)
    assert len(answer) > 0
    
    # Assert structured Markdown headings and bullet points exist
    assert "###" in answer or "##" in answer, "Expected structured markdown headings in clarification"
    assert "-" in answer or "*" in answer, "Expected bulleted list in clarification"
    
    # Verify core grounding and clarifying question keywords
    lower_answer = answer.lower()
    assert "store_sales" in lower_answer, "Expected schema tables to be referenced"
    assert "weekly_revenue" in lower_answer or "revenue" in lower_answer, "Expected schema columns to be referenced"
    assert "?" in answer, "Expected clarifying questions in the response"
    
    print("[+] Unit test passed successfully!")


def test_clarification_orchestration_flow():
    print("\n==================================================")
    print("RUNNING CLARIFICATION ORCHESTRATION FLOW TEST")
    print("==================================================")
    
    # Setup orchestrator with dummy connections
    orchestrator = Orchestrator(
        get_conn=lambda: None,
        release_conn=lambda conn: None
    )
    
    db_id = "test_db_id"
    org_id = "test_org_id"
    user_id = "test_user_id"
    db_type = "postgresql"
    schema_name = "test_schema"
    session_id = f"test_session_{uuid.uuid4().hex[:8]}"

    # --- Case 1: Vague/Ambiguous Query ("Show performance") ---
    print("\n--- Case 1: Vague Query ('Show performance') ---")
    query_1 = "Show performance"
    print(f"User: {query_1}")
    
    # Mock retriever to return a schema
    orchestrator.retriever.run = lambda *a, **kw: [
        {
            "table_name": "store_sales",
            "columns": [
                {"name": "store_id", "type": "integer"},
                {"name": "weekly_revenue", "type": "numeric"}
            ]
        }
    ]
    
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
    print(f"Assistant Answer:\n{result_1.get('answer')}")
    
    assert result_1.get("query_type") == "CLARIFICATION", f"Expected query_type to be 'CLARIFICATION', got '{result_1.get('query_type')}'"
    answer_1 = result_1.get("answer")
    assert "###" in answer_1 or "##" in answer_1
    assert "store_sales" in answer_1.lower()
    
    # --- Case 2: Schema Constraint Time Mismatch ("show the trends over a time") ---
    print("\n--- Case 2: Time Trend Mismatch with no temporal columns ---")
    query_2 = "show the trends over a time"
    print(f"User: {query_2}")
    
    # Mock retriever to return a schema lacking any temporal/time columns or names
    orchestrator.retriever.run = lambda *a, **kw: [
        {
            "table_name": "student_grades",
            "columns": [
                {"name": "student_id", "type": "integer"},
                {"name": "gender", "type": "varchar"},
                {"name": "math_score", "type": "integer"},
                {"name": "reading_score", "type": "integer"}
            ]
        }
    ]
    
    # Invalidate cache and reset session for Case 2
    from core.session_memory import reset_session
    reset_session(session_id)
    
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
    print(f"Assistant Answer:\n{result_2.get('answer')}")
    
    assert result_2.get("query_type") == "CLARIFICATION", f"Expected query_type to be 'CLARIFICATION', got '{result_2.get('query_type')}'"
    answer_2 = result_2.get("answer")
    assert "###" in answer_2 or "##" in answer_2
    assert "date" in answer_2.lower() or "time" in answer_2.lower() or "temporal" in answer_2.lower()
    assert "student_grades" in answer_2.lower()
    
    # --- Case 3: Column Mismatch ("country distribution") ---
    print("\n--- Case 3: Column Mismatch ('country distribution' when only 'location' exists) ---")
    query_3 = "country distribution"
    print(f"User: {query_3}")
    
    # Mock retriever to return a schema with location but no country
    orchestrator.retriever.run = lambda *a, **kw: [
        {
            "table_name": "users",
            "columns": [
                {"name": "user_id", "type": "integer", "description": "Unique user identifier"},
                {"name": "name", "type": "varchar", "description": "User's name"},
                {"name": "location", "type": "varchar", "description": "User's geographic location (city or region)"}
            ]
        }
    ]
    
    # Invalidate cache and reset session for Case 3
    reset_session(session_id)
    
    result_3 = orchestrator.handle(
        query=query_3,
        user_id=user_id,
        org_id=org_id,
        db_id=db_id,
        db_type=db_type,
        schema_name=schema_name,
        session_id=session_id
    )
    
    print(f"Response Query Type: {result_3.get('query_type')}")
    print(f"Assistant Answer:\n{result_3.get('answer')}")
    
    assert result_3.get("query_type") == "CLARIFICATION", f"Expected query_type to be 'CLARIFICATION', got '{result_3.get('query_type')}'"
    answer_3 = result_3.get("answer")
    assert "###" in answer_3 or "##" in answer_3
    assert "location" in answer_3.lower(), "Expected alternative column 'location' to be suggested"
    assert "users" in answer_3.lower(), "Expected table 'users' to be referenced"
    
    # --- Case 4: Deep Schema Mismatch ("show country distribution of users") ---
    print("\n--- Case 4: Deep Schema Mismatch ('show country distribution of users') ---")
    query_4 = "show country distribution of users"
    print(f"User: {query_4}")
    
    # Mock retriever to return a schema with location but no country
    orchestrator.retriever.run = lambda *a, **kw: [
        {
            "table_name": "users",
            "columns": [
                {"name": "user_id", "type": "integer", "description": "Unique user identifier"},
                {"name": "name", "type": "varchar", "description": "User's name"},
                {"name": "location", "type": "varchar", "description": "User's geographic location (city or region)"}
            ]
        }
    ]
    
    # Invalidate cache and reset session for Case 4
    reset_session(session_id)
    
    result_4 = orchestrator.handle(
        query=query_4,
        user_id=user_id,
        org_id=org_id,
        db_id=db_id,
        db_type=db_type,
        schema_name=schema_name,
        session_id=session_id
    )
    
    print(f"Response Query Type: {result_4.get('query_type')}")
    print(f"Assistant Answer:\n{result_4.get('answer')}")
    
    assert result_4.get("query_type") == "CLARIFICATION", f"Expected query_type to be 'CLARIFICATION', got '{result_4.get('query_type')}'"
    answer_4 = result_4.get("answer")
    assert "###" in answer_4 or "##" in answer_4
    assert "location" in answer_4.lower(), "Expected alternative column 'location' to be suggested"
    assert "users" in answer_4.lower(), "Expected table 'users' to be referenced"
    
    print("\n[+] Orchestration clarification flow test passed successfully!")

if __name__ == "__main__":
    test_clarification_agent_unit()
    test_clarification_orchestration_flow()
