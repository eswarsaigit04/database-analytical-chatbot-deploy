import os
import sys
import pandas as pd
import numpy as np

# Set up paths so we can import backend packages
_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from api.routes.dashboard import chart_makers

def test_all_chart_makers():
    print("==================================================")
    print("RUNNING MODULAR CHART MAKERS UNIT TESTS")
    print("==================================================")

    # 1. Area Chart
    print("\nTesting: Area Chart...")
    df_area = pd.DataFrame({
        "time": ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"],
        "value": [10.5, 12.0, 15.2, 11.8]
    })
    comp_area = {"type": "area_chart", "x_key": "time", "y_key": "value"}
    is_valid, err = chart_makers.validate_area_chart(df_area, "time", "value")
    assert is_valid, f"Area chart validation failed: {err}"
    html, err_html = chart_makers.make_area_chart(df_area, comp_area)
    assert html and not err_html, f"Area chart rendering failed: {err_html}"
    print("[+] Area Chart: PASSED")

    # 2. Line Chart
    print("Testing: Line Chart...")
    df_line = pd.DataFrame({
        "date": ["2026-01-01", "2026-01-02", "2026-01-03"],
        "revenue": [100.0, 150.0, 120.0]
    })
    comp_line = {"type": "line_chart", "x_key": "date", "y_key": "revenue"}
    is_valid, err = chart_makers.validate_line_chart(df_line, "date", "revenue")
    assert is_valid, f"Line chart validation failed: {err}"
    html, err_html = chart_makers.make_line_chart(df_line, comp_line)
    assert html and not err_html, f"Line chart rendering failed: {err_html}"
    print("[+] Line Chart: PASSED")

    # 3. Multi-Line Chart
    print("Testing: Multi-Line Chart...")
    df_multi_line = pd.DataFrame({
        "date": ["2026-01-01", "2026-01-01", "2026-01-02", "2026-01-02"],
        "sales": [50.0, 75.0, 60.0, 90.0],
        "region": ["North", "South", "North", "South"]
    })
    comp_multi_line = {"type": "multi_line_chart", "x_key": "date", "y_key": "sales", "color": "region"}
    is_valid, err = chart_makers.validate_multi_line_chart(df_multi_line, "date", "sales", "region")
    assert is_valid, f"Multi-line chart validation failed: {err}"
    html, err_html = chart_makers.make_multi_line_chart(df_multi_line, comp_multi_line)
    assert html and not err_html, f"Multi-line chart rendering failed: {err_html}"
    print("[+] Multi-Line Chart: PASSED")

    # 4. Combo Chart
    print("Testing: Combo Chart...")
    df_combo = pd.DataFrame({
        "period": ["Jan", "Feb", "Mar"],
        "bar_val": [50.0, 70.0, 65.0],
        "line_val": [10.5, 12.0, 11.5]
    })
    comp_combo = {"type": "combo_chart", "x_key": "period", "bar_key": "bar_val", "line_key": "line_val"}
    is_valid, err = chart_makers.validate_combo_chart(df_combo, "period", "bar_val", "line_val")
    assert is_valid, f"Combo chart validation failed: {err}"
    html, err_html = chart_makers.make_combo_chart(df_combo, comp_combo)
    assert html and not err_html, f"Combo chart rendering failed: {err_html}"
    print("[+] Combo Chart: PASSED")

    # 5. Radar Chart
    print("Testing: Radar Chart...")
    df_radar = pd.DataFrame({
        "metric": ["Speed", "Reliability", "Comfort", "Price", "Safety"],
        "score": [8.5, 7.0, 9.0, 6.5, 8.0]
    })
    comp_radar = {"type": "radar_chart", "label_key": "metric", "value_key": "score"}
    is_valid, err = chart_makers.validate_radar_chart(df_radar, "metric", "score")
    assert is_valid, f"Radar chart validation failed: {err}"
    html, err_html = chart_makers.make_radar_chart(df_radar, comp_radar)
    assert html and not err_html, f"Radar chart rendering failed: {err_html}"
    print("[+] Radar Chart: PASSED")

    # 6. Bar Chart
    print("Testing: Bar Chart...")
    df_bar = pd.DataFrame({
        "product": ["A", "B", "C"],
        "qty": [10, 15, 8]
    })
    comp_bar = {"type": "bar_chart", "x_key": "product", "y_key": "qty"}
    is_valid, err = chart_makers.validate_bar_chart(df_bar, "product", "qty")
    assert is_valid, f"Bar chart validation failed: {err}"
    html, err_html = chart_makers.make_bar_chart(df_bar, comp_bar)
    assert html and not err_html, f"Bar chart rendering failed: {err_html}"
    print("[+] Bar Chart: PASSED")

    # 7. Grouped Bar Chart
    print("Testing: Grouped Bar Chart...")
    df_grouped = pd.DataFrame({
        "category": ["X", "X", "Y", "Y"],
        "val": [12, 18, 15, 22],
        "segment": ["SubA", "SubB", "SubA", "SubB"]
    })
    comp_grouped = {"type": "grouped_bar_chart", "x_key": "category", "y_key": "val", "color": "segment"}
    is_valid, err = chart_makers.validate_grouped_bar_chart(df_grouped, "category", "val", "segment")
    assert is_valid, f"Grouped bar chart validation failed: {err}"
    html, err_html = chart_makers.make_grouped_bar_chart(df_grouped, comp_grouped)
    assert html and not err_html, f"Grouped bar chart rendering failed: {err_html}"
    print("[+] Grouped Bar Chart: PASSED")

    # 8. Stacked Bar Chart
    print("Testing: Stacked Bar Chart...")
    df_stacked = pd.DataFrame({
        "category": ["X", "X", "Y", "Y"],
        "val": [12, 18, 15, 22],
        "segment": ["SubA", "SubB", "SubA", "SubB"]
    })
    comp_stacked = {"type": "stacked_bar_chart", "x_key": "category", "y_key": "val", "color": "segment"}
    is_valid, err = chart_makers.validate_stacked_bar_chart(df_stacked, "category", "val", "segment")
    assert is_valid, f"Stacked bar chart validation failed: {err}"
    html, err_html = chart_makers.make_stacked_bar_chart(df_stacked, comp_stacked)
    assert html and not err_html, f"Stacked bar chart rendering failed: {err_html}"
    print("[+] Stacked Bar Chart: PASSED")

    # 9. Horizontal Bar Chart
    print("Testing: Horizontal Bar Chart...")
    df_h_bar = pd.DataFrame({
        "category": ["Category A", "Category B", "Category C"],
        "volume": [320, 480, 290]
    })
    comp_h_bar = {"type": "horizontal_bar_chart", "x_key": "volume", "y_key": "category"}
    is_valid, err = chart_makers.validate_horizontal_bar_chart(df_h_bar, "category", "volume")
    assert is_valid, f"Horizontal bar chart validation failed: {err}"
    html, err_html = chart_makers.make_horizontal_bar_chart(df_h_bar, comp_h_bar)
    assert html and not err_html, f"Horizontal bar chart rendering failed: {err_html}"
    print("[+] Horizontal Bar Chart: PASSED")

    # 10. Pie Chart
    print("Testing: Pie Chart...")
    df_pie = pd.DataFrame({
        "segment": ["Direct", "Referral", "Social"],
        "sessions": [5000, 3000, 2000]
    })
    comp_pie = {"type": "pie_chart", "label_key": "segment", "value_key": "sessions"}
    is_valid, err = chart_makers.validate_pie_chart(df_pie, "segment", "sessions")
    assert is_valid, f"Pie chart validation failed: {err}"
    html, err_html = chart_makers.make_pie_chart(df_pie, comp_pie)
    assert html and not err_html, f"Pie chart rendering failed: {err_html}"
    print("[+] Pie Chart: PASSED")

    # 11. Donut Chart
    print("Testing: Donut Chart...")
    df_donut = pd.DataFrame({
        "channel": ["Email", "Paid Search", "Organic"],
        "revenue": [12000, 18000, 15000]
    })
    comp_donut = {"type": "donut_chart", "label_key": "channel", "value_key": "revenue"}
    is_valid, err = chart_makers.validate_donut_chart(df_donut, "channel", "revenue")
    assert is_valid, f"Donut chart validation failed: {err}"
    html, err_html = chart_makers.make_donut_chart(df_donut, comp_donut)
    assert html and not err_html, f"Donut chart rendering failed: {err_html}"
    print("[+] Donut Chart: PASSED")

    # 12. Sunburst Chart
    print("Testing: Sunburst Chart...")
    df_sunburst = pd.DataFrame({
        "department": ["Engineering", "Engineering", "Sales", "Sales"],
        "role": ["Frontend", "Backend", "Inside", "Enterprise"],
        "count": [15, 25, 10, 12]
    })
    comp_sunburst = {"type": "sunburst_chart", "path": ["department", "role"], "value_key": "count"}
    is_valid, err = chart_makers.validate_sunburst_chart(df_sunburst, ["department", "role"], "count")
    assert is_valid, f"Sunburst chart validation failed: {err}"
    html, err_html = chart_makers.make_sunburst_chart(df_sunburst, comp_sunburst)
    assert html and not err_html, f"Sunburst chart rendering failed: {err_html}"
    print("[+] Sunburst Chart: PASSED")

    # 13. Map Chart (Choropleth Mode)
    print("Testing: Map Chart (Choropleth)...")
    df_map = pd.DataFrame({
        "country": ["United States", "Canada", "Germany", "Japan"],
        "users": [50000, 15000, 22000, 18000]
    })
    comp_map = {"type": "map_chart", "location": "country", "color": "users"}
    is_valid, err = chart_makers.validate_map_chart(df_map, None, None, "country")
    assert is_valid, f"Map chart validation failed: {err}"
    html, err_html = chart_makers.make_map_chart(df_map, comp_map)
    assert html and not err_html, f"Map chart rendering failed: {err_html}"
    print("[+] Map Chart: PASSED")

    # 14. Histogram
    print("Testing: Histogram...")
    df_histo = pd.DataFrame({
        "scores": [65, 72, 85, 90, 78, 62, 88, 95, 81, 74, 89, 91]
    })
    comp_histo = {"type": "histogram", "x_key": "scores"}
    is_valid, err = chart_makers.validate_histogram(df_histo, "scores")
    assert is_valid, f"Histogram validation failed: {err}"
    html, err_html = chart_makers.make_histogram(df_histo, comp_histo)
    assert html and not err_html, f"Histogram rendering failed: {err_html}"
    print("[+] Histogram: PASSED")

    print("\n==================================================")
    print("ALL 14 MODULAR CHART MAKERS VALIDATED SUCCESSFULLY!")
    print("==================================================")

if __name__ == "__main__":
    test_all_chart_makers()
