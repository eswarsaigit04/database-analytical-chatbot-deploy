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

from agents.response_types.explanation_response_agent import ExplanationResponseAgent
from core.orchestrator import Orchestrator
from pipeline.connection_manager import get_connection, release_connection

def test_explanation_agent_unit():
    print("\n==================================================")
    print("RUNNING EXPLANATION RESPONSE AGENT UNIT TEST")
    print("==================================================")
    
    agent = ExplanationResponseAgent()
    query = "Explain Customer Acquisition Cost (CAC)"
    
    mock_schema = [
        {
            "table_name": "marketing_spend",
            "columns": [
                {"name": "campaign_cost", "type": "numeric", "description": "Cost of marketing campaign"},
                {"name": "conversions", "type": "integer", "description": "Number of new customers acquired"}
            ]
        }
    ]
    
    print(f"[*] Running agent.run for concept: '{query}'")
    answer = agent.run(
        query=query,
        retrieved_schemas=mock_schema
    )
    
    print("\n--- AGENT ANSWER ---")
    print(answer)
    print("--------------------\n")
    
    assert isinstance(answer, str)
    assert len(answer) > 0
    
    # Assert headers exist (logical structure using markdown headings)
    assert "###" in answer or "##" in answer, "Expected structured markdown headings in response"
    lower_answer = answer.lower()
    assert any(w in lower_answer for w in ["formula", "calculation", "calculated", "computed"]), "Expected explanation to discuss the formula/calculation"

    assert "why" in lower_answer or "matters" in lower_answer or "importance" in lower_answer or "benefit" in lower_answer, "Expected explanation to discuss importance"
    assert "grounding" in lower_answer or "database" in lower_answer or "schema" in lower_answer or "marketing_spend" in lower_answer, "Expected explanation to discuss database grounding"
    
    # Assert database grounding references our mock schema
    assert "marketing_spend" in answer, "Expected database grounding to reference marketing_spend table"
    assert "campaign_cost" in answer, "Expected database grounding to reference campaign_cost column"
    
    # Assert follow-up question format matches: "Do you want me to {related action} this?"
    assert "do you want me to " in lower_answer, "Expected proactive follow-up starting with 'Do you want me to'"
    assert answer.strip().rstrip("*_` ").endswith("?"), "Expected response to end with a question mark"
    assert not answer.strip().startswith("```"), "Expected response to not be wrapped in global code blocks"
    
    print("[+] Unit test passed successfully!")


def test_explanation_orchestration_flow():
    print("\n==================================================")
    print("RUNNING EXPLANATION ORCHESTRATION FLOW TEST")
    print("==================================================")
    
    db_id = "b3300ce1-2e34-4fac-a800-c10d12b214c1"
    org_id = "org1-a3af7e"
    user_id = "5b0f95cd-c6bd-465e-9018-3c2ef09a3aec"
    db_type = "postgresql"
    schema_name = "upl_org1_a3af7e_medical_appointments_db"

    def get_conn_wrapper():
        return get_connection(db_id)

    def release_conn_wrapper(conn):
        release_connection(db_id, conn)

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
    session_id = f"test_session_{uuid.uuid4().hex[:8]}"

    # --- Case 1: Pure Explanation Intent ---
    print("\n--- Case 1: Pure Explanation ('Explain what the medical_appointment table is') ---")
    query_1 = "Explain what the medical_appointment table is"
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
    print(f"Assistant Answer:\n{result_1.get('answer')}")
    
    assert result_1.get("query_type") in ("SIMPLE_QA", "ANALYSIS"), f"Expected query_type to be 'SIMPLE_QA' or 'ANALYSIS', got '{result_1.get('query_type')}'"
    answer_1 = result_1.get("answer")
    assert "###" in answer_1 or "##" in answer_1, "Expected structured markdown headings in response"
    assert "appointment" in answer_1.lower() or "patient" in answer_1.lower(), "Expected explanation to cover medical_appointment table"
    assert "do you want me to " in answer_1.lower()
    assert answer_1.strip().rstrip("*_` ").endswith("?")
    
    # --- Case 2: Database Query (Simple QA) ---
    print("\n--- Case 2: DB Query ('List the first 5 patients with their age') ---")
    query_2 = "List the first 5 patients with their age"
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
    print(f"Response Markdown Type: {result_2.get('markdown_type')}")
    print(f"Assistant Answer:\n{result_2.get('answer')}")
    print(f"Generated SQL:\n{result_2.get('sql')}")
    
    query_type = result_2.get("query_type")
    assert query_type in ("SIMPLE_QA", "ANALYSIS", "CLARIFICATION"), f"Expected query_type to be 'SIMPLE_QA', 'ANALYSIS' or 'CLARIFICATION', got '{query_type}'"
    if query_type in ("SIMPLE_QA", "ANALYSIS"):
        assert result_2.get("markdown_type") in ("type1_plain", "type5_table"), f"Expected markdown_type to be 'type1_plain' or 'type5_table', got '{result_2.get('markdown_type')}'"
        assert result_2.get("sql") is not None


    
    answer_2 = result_2.get("answer")
    assert "###" in answer_2 or "##" in answer_2 or "|" in answer_2, "Expected structured markdown headings or a table in response"
    print("\n[+] Orchestration flow test passed successfully!")


if __name__ == "__main__":
    test_explanation_agent_unit()
    test_explanation_orchestration_flow()
