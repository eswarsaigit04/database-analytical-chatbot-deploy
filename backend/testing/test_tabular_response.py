import os
import sys

# Set up paths so we can import backend packages
_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))

from agents.response_types.tabular_response_agent import TabularResponseAgent

def test_tabular_response_agent():
    print("[*] Instantiating TabularResponseAgent...")
    agent = TabularResponseAgent()
    
    query = "Show a list of top 5 high-income patients and their details"
    sql_results = [
        {"patient_name": "John Doe", "age": 45, "income": 120000.0, "status": "Active", "visit_date": "2026-01-15"},
        {"patient_name": "Jane Smith", "age": 52, "income": 98000.5, "status": "Active", "visit_date": "2026-02-10"},
        {"patient_name": "Bob Johnson", "age": 39, "income": 85000.0, "status": "Inactive", "visit_date": "2026-03-01"},
        {"patient_name": "Alice Williams", "age": 61, "income": 110000.0, "status": "Active", "visit_date": "2026-01-20"},
        {"patient_name": "Charlie Brown", "age": 28, "income": 75000.0, "status": "Active", "visit_date": "2026-02-15"}
    ]
    understanding = {
        "intent": "DB_QUERY",
        "metrics": ["income"],
        "filters": []
    }
    
    print(f"[*] Running agent for query: '{query}'")
    answer = agent.run(
        query=query,
        sql_results=sql_results,
        understanding=understanding
    )
    
    print("\n--- AGENT ANSWER ---")
    print(answer)
    print("--------------------\n")
    
    assert isinstance(answer, str), "Expected answer to be a string"
    assert len(answer) > 0, "Expected answer to be non-empty"
    
    # Check that it contains key sections (case-insensitive or soft matching)
    lower_answer = answer.lower()
    assert "executive summary" in lower_answer, "Expected answer to contain Executive Summary"
    assert "tabular data" in lower_answer or "|" in lower_answer, "Expected answer to contain tabular data / markdown table"
    assert "key insights" in lower_answer or "insights" in lower_answer, "Expected answer to contain Key Insights"
    
    # Check that it does not contain a global markdown code block wrapping
    assert not answer.strip().startswith("```markdown"), "Answer should not be wrapped in a global markdown code block"
    assert not answer.strip().startswith("```"), "Answer should not be wrapped in a global code block"
    
    print("[+] SUCCESS: TabularResponseAgent validated successfully!")

if __name__ == "__main__":
    test_tabular_response_agent()
