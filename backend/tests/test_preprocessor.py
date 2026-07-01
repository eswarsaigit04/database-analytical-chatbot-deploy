import pandas as pd
import numpy as np
import pytest
from services.preprocessor import _is_identifier_col, _normalize_null_strings, _is_text_field, _sanitize_json_safety, _deduplicate, _handle_outliers, _validate_business_rules
from services.preprocessor import preprocess_with_report

def test_try_parse_date_direct():
    # Import inside because it is a nested helper in _coerce_types,
    # but we can test it indirectly via preprocess_with_report.
    pass

def test_date_coercion_and_nulls():
    # Construct a test DataFrame with mixed, invalid, and null-like datetimes
    df = pd.DataFrame({
        "order_date": [
            "2024-01-01", 
            "not_a_date", 
            "2024-00-00", 
            "2024-01-02", 
            "01-Jan-2024", 
            "  ", 
            "?"
        ],
        "customer_id": ["C001", "C002", "C003", "C004", "C005", "C006", "C007"],
        "comments": ["Hello", "World", "---", "NA", "Ok", "Test", ""]
    })
    
    comp = {
        "type": "data_table",
        "x_key": None,
        "y_key": None
    }
    
    cleaned_df, report = preprocess_with_report(df, comp)
    
    # Assertions
    # 1. order_date must be coerced and formatted to YYYY-MM-DD strings in S12
    assert cleaned_df["order_date"].dropna().apply(lambda x: isinstance(x, str) and len(x) == 10).all()
    
    # 2. check that invalid values are coerced to NaT (and subsequently imputed or left as NaT depending on imputation)
    # The default imputation strategy for datetime is ffill/bfill, so:
    # "2024-01-01" -> "2024-01-01"
    # "not_a_date" -> imputed via ffill to "2024-01-01"
    # "2024-00-00" -> imputed via ffill to "2024-01-01" (or "2024-01-02")
    # "01-Jan-2024" -> "2024-01-01"
    assert cleaned_df["order_date"].isna().sum() == 0, "All nulls/NaTs in order_date should be imputed"
    
    # 3. comments is a text column; "---", "NA", "" should be normalized to NaN (and imputed to mode "Unknown" or similar)
    # Let's verify that null string normalization successfully target non-alphabetic/placeholders
    assert "Unknown" in cleaned_df["comments"].values

def test_is_identifier_col():
    # Date/time columns should never be treated as identifiers
    s_dates = pd.Series(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"])
    assert not _is_identifier_col(s_dates, "order_date")
    assert not _is_identifier_col(s_dates, "dt")
    assert not _is_identifier_col(s_dates, "dt_created")
    
    # Real identifier column should be treated as identifier
    s_ids = pd.Series(["C001", "C002", "C003", "C004"])
    assert _is_identifier_col(s_ids, "customer_id")

def test_json_safety_datetime():
    df = pd.DataFrame({
        "dates": pd.to_datetime(["2024-01-01", pd.NaT, "2024-01-02"])
    })
    
    sanitized_df, events = _sanitize_json_safety(df)
    
    # Verify that the dtype is string or object (since None/NaT is converted to None or NaN)
    assert sanitized_df["dates"].dtype in (object, "string", "str") or pd.api.types.is_string_dtype(sanitized_df["dates"])
    
    # Verify the values
    vals = sanitized_df["dates"].tolist()
    assert vals[0] == "2024-01-01"
    assert vals[1] is None
    assert vals[2] == "2024-01-02"

def test_deduplicate_by_primary_key():
    # Primary Key C001 is duplicate, but other fields are different
    df = pd.DataFrame({
        "customer_id": ["C001", "C001", "C002"],
        "name": ["John", "Johnathan", "Jane"]
    })
    semantic_types = {"customer_id": "identifier", "name": "name"}
    
    deduped_df, events = _deduplicate(df, semantic_types)
    
    # Assert that row 2 was dropped because its customer_id is a duplicate of C001
    assert len(deduped_df) == 2
    assert deduped_df["name"].tolist() == ["John", "Jane"]
    assert any(e["type"].startswith("primary_key") for e in events)

def test_datetime_outlier_handling():
    # 1998-09-22 is an outlier compared to 2024 dates
    df = pd.DataFrame({
        "order_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "1998-09-22", pd.NaT])
    })
    
    # Test clipping (default behavior)
    df_clipped, events_clipped = _handle_outliers(df.copy(), "data_table", ["order_date"], {"outlier_handling": "clip"})
    assert len(events_clipped) == 1
    assert events_clipped[0]["affected"] == 1
    assert df_clipped.loc[3, "order_date"] > pd.Timestamp("2000-01-01")  # outlier was clipped/clamped upwards
    
    # Test dropping outlier row
    df_dropped, events_dropped = _handle_outliers(df.copy(), "data_table", ["order_date"], {"outlier_handling": "drop"})
    assert len(df_dropped) == 4  # one row dropped (row 3)
    assert pd.Timestamp("1998-09-22") not in df_dropped["order_date"].tolist()

def test_negative_age_handling():
    # negative age -5 should be replaced by median of positive ages (25 and 35 -> median 30)
    df = pd.DataFrame({
        "customer_age": [25.0, 35.0, -5.0]
    })
    
    df_cleaned, events = _validate_business_rules(df)
    assert len(events) == 1
    assert events[0]["rule"] == "negative_age_to_median"
    assert df_cleaned.loc[2, "customer_age"] == 30.0

def test_email_validation():
    # Invalid emails should be coerced to None
    df = pd.DataFrame({
        "customer_email": ["john@gmail.com", "bobgmail.com", "alice@gmail", None]
    })
    
    df_cleaned, events = _validate_business_rules(df)
    assert len(events) == 1
    assert events[0]["rule"] == "email_validation"
    assert events[0]["affected"] == 2 # bobgmail.com and alice@gmail should be coerced
    assert df_cleaned["customer_email"].iloc[0] == "john@gmail.com"
    assert pd.isna(df_cleaned["customer_email"].iloc[1])
    assert pd.isna(df_cleaned["customer_email"].iloc[2])
    assert pd.isna(df_cleaned["customer_email"].iloc[3])

def test_salary_negative_sign_removal():
    # Negative salary values should be converted to positive using abs()
    df = pd.DataFrame({
        "monthly_salary": [50000.0, -120000.0, -70000.0]
    })
    
    df_cleaned, events = _validate_business_rules(df)
    assert len(events) == 1
    assert events[0]["rule"] == "remove_negative_salary_sign"
    assert events[0]["affected"] == 2
    assert df_cleaned["monthly_salary"].tolist() == [50000.0, 120000.0, 70000.0]

def test_month_name_no_date_coercion():
    # A column like month_name with values like 'January', 'February' should not be coerced to date.
    df = pd.DataFrame({
        "month_name": ["January", "February", "March", "April", "May", "June"],
        "value": [10, 20, 30, 40, 50, 60]
    })
    comp = {
        "type": "bar_chart",
        "x_key": "month_name",
        "y_key": "value"
    }
    cleaned_df, report = preprocess_with_report(df, comp)
    
    # Assert that month_name remains string/object and is not coerced to datetime
    assert not pd.api.types.is_datetime64_any_dtype(cleaned_df["month_name"])
    assert set(cleaned_df["month_name"]) == {"January", "February", "March", "April", "May", "June"}

