import os
import sys

# Set up paths so we can import backend packages
_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))

from agents.response_types.pros_and_cons_response_agent import ProsAndConsResponseAgent
from agents.summary_agent import SummaryAgent


def test_pros_and_cons_response_agent():
    print("[*] Instantiating ProsAndConsResponseAgent...")
    agent = ProsAndConsResponseAgent()

    query = "What are the pros and cons of migrating our analytics DB to Snowflake?"
    sql_results = []
    understanding = {
        "intent": "EXPLAIN",
        "metrics": [],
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

    # Check that it contains key sections from the template
    assert "# Pros & Cons of" in answer, "Expected answer to contain topic heading"
    assert "## Overview" in answer, "Expected answer to contain Overview heading"
    assert "## Pros" in answer, "Expected answer to contain Pros heading"
    assert "## Cons" in answer, "Expected answer to contain Cons heading"
    assert "## Best Suited For" in answer, "Expected answer to contain Best Suited For heading"
    assert "## Not Ideal For" in answer, "Expected answer to contain Not Ideal For heading"
    assert "## Final Verdict" in answer, "Expected answer to contain Final Verdict heading"

    print("[+] SUCCESS: ProsAndConsResponseAgent validated successfully!")


def test_summary_agent_routing_to_pros_and_cons():
    print("[*] Instantiating SummaryAgent...")
    agent = SummaryAgent()

    query = "What are the pros and cons of using a column store?"
    sql_results = []
    understanding = {
        "intent": "EXPLAIN",
        "metrics": [],
        "filters": []
    }

    print(f"[*] Running SummaryAgent for query: '{query}'")
    answer, markdown_type = agent.run(
        query=query,
        sql_results=sql_results,
        understanding=understanding
    )

    print(f"[*] Selected markdown_type: {markdown_type}")
    print("\n--- SUMMARY ANSWER ---")
    print(answer)
    print("--------------------\n")

    assert markdown_type == "type9_pros_cons", f"Expected markdown_type to be 'type9_pros_cons', got '{markdown_type}'"
    assert "# Pros & Cons of" in answer, "Expected answer to follow the pros and cons template"
    print("[+] SUCCESS: SummaryAgent routing to ProsAndConsResponseAgent validated successfully!")


if __name__ == "__main__":
    test_pros_and_cons_response_agent()
    test_summary_agent_routing_to_pros_and_cons()
