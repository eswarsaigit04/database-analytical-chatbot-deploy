import os
import sys

# Set up paths so we can import backend packages
_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))

from agents.response_types.ranking_response_agent import RankingResponseAgent

def test_ranking_response_agent():
    print("[*] Instantiating RankingResponseAgent...")
    agent = RankingResponseAgent()
    
    query = "Rank the top 5 product categories by total sales volume"
    sql_results = [
        {"category": "Electronics", "sales_volume": 12500, "revenue": 890000.0},
        {"category": "Clothing", "sales_volume": 9800, "revenue": 450000.0},
        {"category": "Home & Garden", "sales_volume": 5200, "revenue": 280000.0},
        {"category": "Sporting Goods", "sales_volume": 3100, "revenue": 195000.0},
        {"category": "Beauty & Health", "sales_volume": 1500, "revenue": 85000.0}
    ]
    understanding = {
        "intent": "DB_QUERY",
        "metrics": ["sales_volume", "revenue"],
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
    
    lower_answer = answer.lower()
    # Check that it contains key sections
    assert "executive summary" in lower_answer, "Expected answer to contain Executive Summary"
    assert "|" in lower_answer, "Expected answer to contain a markdown table"
    assert "insights" in lower_answer, "Expected answer to contain Key Insights"
    
    # Check that it contains ranking medal icons
    assert "🥇" in answer or "1" in answer, "Expected 1st place medal/priority"
    assert "🥈" in answer or "2" in answer, "Expected 2nd place medal/priority"
    assert "🥉" in answer or "3" in answer, "Expected 3rd place medal/priority"
    
    # Check for the proactive suggestion format
    assert "do you want me to " in lower_answer, "Expected proactive suggestion starting with 'Do you want me to'"
    assert answer.strip().rstrip("*_` ").endswith("?"), "Expected answer to end with a question mark"
    
    # Check that it does not contain a global markdown code block wrapping
    assert not answer.strip().startswith("```markdown"), "Answer should not be wrapped in a global markdown code block"
    assert not answer.strip().startswith("```"), "Answer should not be wrapped in a global code block"
    
    print("[+] SUCCESS: RankingResponseAgent validated successfully!")

if __name__ == "__main__":
    test_ranking_response_agent()
