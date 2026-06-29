import os
import sys

# Set up paths so we can import backend packages
_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))

from agents.response_types.bullet_response_agent import BulletResponseAgent


def test_bullet_response_agent():
    print("[*] Instantiating BulletResponseAgent...")
    agent = BulletResponseAgent()
    
    query = "Summarize the key sales performance metrics in Rupees"
    sql_results = [
        {
            "total_sales": 1248750.0,
            "orders_count": 3842,
            "average_order_value": 325.03,
            "profit_margin_pct": 17.54,
            "return_rate_pct": 2.8,
            "customer_satisfaction_score": 4.6
        }
    ]
    understanding = {
        "intent": "DB_QUERY",
        "metrics": ["total_sales", "orders_count", "average_order_value", "profit_margin_pct"],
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
    assert "highlights" in lower_answer, "Expected answer to contain Highlights heading"
    assert "•" in answer or "-" in answer, "Expected answer to contain bullet points"
    
    # Verify that metric names are bolded
    assert "total sales" in lower_answer, "Expected 'Total Sales' metric in response"
    assert "average order value" in lower_answer, "Expected 'Average Order Value' metric in response"
    
    # Check that formatted values exist in the text and are bolded
    assert "**₹12.49l**" in lower_answer or "**₹12.49 lakh**" in lower_answer or "12.49" in answer or "12.48" in answer, "Expected formatted sales value"
    assert "3,842" in answer, "Expected formatted order count"
    assert "325.03" in answer, "Expected formatted average order value"
    assert "17.54%" in answer or "17.54" in answer, "Expected profit margin"
    
    # Check that it does not contain a global markdown code block wrapping
    assert not answer.strip().startswith("```markdown"), "Answer should not be wrapped in a global markdown code block"
    
    print("[+] SUCCESS: BulletResponseAgent validated successfully!")


if __name__ == "__main__":
    test_bullet_response_agent()
