import os
import sys
import json

# Set up paths so we can import backend packages
_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))

from agents.response_types.kpi_response_agent import KpiResponseAgent


def test_single_kpi_response():
    print("[*] Running Single KPI unit test...")
    agent = KpiResponseAgent()
    
    query = "What is the total revenue from all pizza sales in Rupees?"
    sql_results = [
        {"total_revenue": 1248750.0}
    ]
    understanding = {
        "intent": "DB_QUERY",
        "metrics": ["total_revenue"],
        "filters": []
    }
    
    answer = agent.run(
        query=query,
        sql_results=sql_results,
        understanding=understanding
    )
    
    print("\n--- SINGLE KPI ANSWER ---")
    print(answer)
    print("-------------------------\n")
    
    assert isinstance(answer, str), "Expected answer to be a string"
    assert len(answer) > 0, "Expected answer to be non-empty"
    assert "```kpi_card" in answer, "Expected answer to contain ```kpi_card fenced block"
    
    # Parse and validate the kpi_card JSON
    block_start = answer.find("```kpi_card") + len("```kpi_card")
    block_end = answer.find("```", block_start)
    assert block_end != -1, "Expected kpi_card block to close with ```"
    
    json_str = answer[block_start:block_end].strip()
    kpi_data = json.loads(json_str)
    
    assert "title" in kpi_data
    assert "value" in kpi_data
    assert "period" in kpi_data
    assert "change" in kpi_data
    assert "insight" in kpi_data
    assert "icon" in kpi_data
    
    assert isinstance(kpi_data["value"], str)
    assert "1,248,750" in kpi_data["value"] or "12,48,750" in kpi_data["value"]
    assert kpi_data["period"] is None or kpi_data["period"] == ""
    assert kpi_data["change"] is None or kpi_data["change"] == ""
    
    # Verify icon is strictly from the hardcoded KPI_CARD_ICONS list
    icon = kpi_data["icon"]
    from agents.kpi_widget_agent import KPIWidgetAgent
    assert icon in KPIWidgetAgent.KPI_CARD_ICONS, f"Icon '{icon}' must be strictly from hardcoded KPI_CARD_ICONS"
    
    print("[+] Single KPI unit test passed successfully!")


def test_multiple_kpis_response():
    print("[*] Running Multiple KPIs unit test...")
    agent = KpiResponseAgent()
    
    query = "What are the total revenue, total orders, and average order value in Rupees?"
    sql_results = [
        {
            "total_revenue": 1248750.0,
            "total_orders": 15000,
            "average_order_value": 83.25
        }
    ]
    understanding = {
        "intent": "DB_QUERY",
        "metrics": ["total_revenue", "total_orders", "average_order_value"],
        "filters": []
    }
    
    answer = agent.run(
        query=query,
        sql_results=sql_results,
        understanding=understanding
    )
    
    print("\n--- MULTIPLE KPIS ANSWER ---")
    print(answer)
    print("----------------------------\n")
    
    assert isinstance(answer, str), "Expected answer to be a string"
    assert len(answer) > 0, "Expected answer to be non-empty"
    
    # In Multiple KPIs mode, it should NOT output a kpi_card block
    assert "```kpi_card" not in answer, "Expected answer to NOT contain ```kpi_card block for multiple KPIs"
    
    lower_answer = answer.lower()
    # Check for Markdown table structure
    assert "|" in answer, "Expected markdown table structure"
    
    # It should have exactly two columns: Metric and Value
    assert "metric" in lower_answer, "Expected table column 'Metric'"
    assert "value" in lower_answer, "Expected table column 'Value'"
    
    # Period and Change columns must NOT be present
    assert "period" not in lower_answer, "Obsolete column 'Period' should not be present in table"
    assert "change vs previous period" not in lower_answer, "Obsolete column 'Change' should not be present in table"
    
    # Check for the values/metrics present in the table
    assert "revenue" in lower_answer, "Expected 'Revenue' in table"
    assert "orders" in lower_answer, "Expected 'Orders' in table"
    
    # Check that formatted values exist in the text
    assert "1,248,750" in answer or "12,48,750" in answer, "Expected formatted revenue in table"
    assert "15,000" in answer, "Expected formatted order count in table"
    assert "83.25" in answer, "Expected formatted average order value in table"
    
    # Check that hardcoded keys enclosed in colons are prepended to the metrics
    from agents.kpi_widget_agent import KPIWidgetAgent
    
    has_valid_icons = False
    for line in answer.split("\n"):
        if "|" in line and ("revenue" in line.lower() or "orders" in line.lower() or "value" in line.lower()):
            cells = [c.strip() for c in line.split("|") if c.strip()]
            if cells:
                metric_cell = cells[0]
                # Match pattern :icon_key: Metric Name
                match = re.match(r"^:([a-zA-Z0-9-_]+):\s*(.*)$", metric_cell)
                if match:
                    icon_key = match.group(1)
                    if icon_key in KPIWidgetAgent.KPI_CARD_ICONS:
                        has_valid_icons = True
                        break
    
    assert has_valid_icons, f"Expected table metrics to have prepended hardcoded Lucide keys, e.g. :coins: Total Revenue"
    
    print("[+] Multiple KPIs unit test passed successfully!")


if __name__ == "__main__":
    import re
    test_single_kpi_response()
    test_multiple_kpis_response()
