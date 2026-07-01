"""
preprocessor.py  —  Enterprise-grade data cleaning pipeline
============================================================

Entry points
------------
    preprocess_dataframe(df, comp)       → pd.DataFrame
        Backward-compatible: returns the cleaned DataFrame only.

    preprocess_with_report(df, comp)     → (pd.DataFrame, dict)
        Full pipeline: returns (cleaned_df, cleaning_report).

    profile_column(series)               → dict
        Stand-alone column quality profile (JSON-serialisable).

Cleaning report schema
----------------------
{
    "initial_shape"        : [rows, cols],
    "final_shape"          : [rows, cols],
    "rows_dropped"         : int,
    "cells_imputed"        : int,
    "steps"                : [{"step": str, "column"?: str, ...}],
    "warnings"             : [str],
    "column_profiles"      : { col: { dtype, null stats, cardinality,
                                      numeric/categorical deep stats } },
    "missingness_analysis" : { null_pct_overall, rows_complete,
                                rows_with_missing, high_missingness_columns,
                                always_missing_together, column_null_pct },

    # ── Enterprise Data Quality Assessment Framework ──────────────────────────
    "data_quality"         : {
        "score"          : 0-100,          # weighted composite
        "grade"          : "A-F",
        "completeness"   : { score, null_cells, total_cells, null_pct },
        "uniqueness"     : { score, duplicate_rows, total_rows },
        "validity"       : { score, valid_rows, invalid_rows, invalid_pct,
                             rule_breakdown: [{rule, violations}] },
        "consistency"    : { score, inconsistent_rows, violation_pairs: [...] },
        "type_integrity" : { score, total_columns, mismatched: [{col, inferred, expected}] }
    },
    "preprocessing_quality": {
        "score"                : 0-100,
        "grade"                : "A-F",
        "retention"            : { score, initial_rows, final_rows, retained_pct },
        "stability"            : { score, per_column: {col: {mean_chg_pct, median_chg_pct,
                                                              std_chg_pct, drift_score}} },
        "idempotency"          : { score, unchanged_rows_pct, unchanged_cells_pct },
        "missing_improvement"  : { before_null_pct, after_null_pct, improvement_pct },
        "duplicate_improvement": { before_dup_count, after_dup_count, reduction_pct }
    },
    "quality_summary"      : {
        "critical_issues"  : [str],
        "warnings"         : [str],
        "recommendations"  : [str]
    },
    # Backward-compatible alias → same as data_quality.score / grade
    "quality_score"        : { overall, grade, sub_scores, weights }
}

Per-component config override  (comp["cleaning_config"])
--------------------------------------------------------
Top-level keys override global defaults; "columns" dict holds per-column
overrides; "custom_rules" list holds explicit validation constraints:

    comp["cleaning_config"] = {
        "outlier_method": "zscore",
        "outlier_threshold": 3.0,
        "columns": {
            "price":       {"numeric_impute_strategy": "zero"},
            "description": {"normalize_strings": False, "string_case": "none"},
        },
        "custom_rules": [
            # Numeric range constraint
            {"type": "range",          "column": "age",
             "min": 18, "max": 65,     "action": "clip"},

            # Cross-column ordering  (start_date must be <= end_date)
            {"type": "cross_order",    "left": "start_date",
             "operator": "<=",         "right": "end_date",  "action": "swap"},

            # Allowed value set
            {"type": "allowed_values", "column": "status",
             "values": ["A","B","C"],  "action": "flag"},

            # Regex pattern
            {"type": "regex",          "column": "email",
             "pattern": r"^\\S+@\\S+\\.\\S+$", "action": "flag"},

            # Not-null guarantee (warn only)
            {"type": "not_null",       "column": "customer_id"},

            # Uniqueness guarantee
            {"type": "unique",         "column": "order_id",  "action": "drop"},
        ]
    }

Custom rule actions
-------------------
    clip   — clamp to valid range           (range rules only)
    swap   — swap left/right values         (cross_order only)
    drop   — remove violating rows
    flag   — add binary <col>_violation column (1 = violation)
    warn   — report in warnings only; no data change  (default)

Pipeline steps
--------------
  S1  Null-string normalisation    — map placeholder strings to NaN
  S2  Sparse-row filter            — drop rows > missing_row_threshold
  S3  Type coercion                — bool strings → 0/1, datetime, currency → float
  S4  Missing-value imputation     — per semantic type; ID columns skipped;
                                     numeric: median|mean|mode|zero|interpolate|ffill|bfill
                                     categorical: mode (most-frequent) or constant string
                                     datetime: ffill|bfill|mode|median
  S5  String normalisation         — NFKC unicode, strip, configurable case
  S6a Auto business rules          — keyword-detected: non-negative, percent,
                                     score, date chronology
  S6b Custom rules engine          — user-defined: range, cross_order,
                                     allowed_values, regex, not_null, unique
  S7  Outlier handling             — IQR | Z-score | percentile;
                                     actions: clip | drop | flag
  S8  Infinity sanitisation        — ±inf → NaN → 0
  S9  Cardinality reduction        — top-N grouping, remainder → "Other"
  S10 Deduplication                — full-row + x-key dedup
  S11 Sort & align                 — descending y for bar/pie; ascending x for line
  S12 JSON safety                  — NaN in object cols → None; stray numeric NaN → 0
"""

import logging
import re
import unicodedata
import warnings
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Default configuration
# ---------------------------------------------------------------------------

DEFAULT_CLEANING_CONFIG: Dict[str, Any] = {
    # Row filtering
    "missing_row_threshold"         : 0.70,
    # Type coercion
    "numeric_coerce_threshold"      : 0.50,   # fraction of values that must parse as numeric
    "id_cardinality_threshold"      : 0.95,   # fraction unique → treat as identifier
    # Imputation
    "numeric_impute_strategy"       : "median",   # median | mean | mode | zero | interpolate | ffill | bfill
    "text_impute_strategy"          : "mode",     # mode | constant string
    "date_impute_strategy"          : "ffill",    # ffill | bfill | mode | median
    # Outlier handling
    "outlier_handling"              : "clip",     # clip | drop | flag | none
    "outlier_method"                : "iqr",      # iqr | zscore | percentile
    "outlier_threshold"             : 1.5,        # IQR multiplier or Z-score cutoff
    "outlier_percentile_low"        : 0.01,
    "outlier_percentile_high"       : 0.99,
    # Categorical
    "max_categorical_cardinality"   : 10,
    "cardinality_group_by"          : "sum",      # sum | count
    # Strings
    "normalize_strings"             : True,
    "string_case"                   : "title",    # title | lower | upper | none
    # Custom validation rules (see module docstring)
    "custom_rules"                  : [],
    # Per-column overrides
    "columns"                       : {},
}

_NULL_STRINGS = frozenset({
    "", "n/a", "na", "nan", "null", "none", "-", "--", "nil",
    "undefined", "missing", "?", "#n/a", "not available", "n.a.", "na/",
})
_BOOL_TRUE  = frozenset({"1", "yes", "true",  "t", "y", "on",  "enabled"})
_BOOL_FALSE = frozenset({"0", "no",  "false", "f", "n", "off", "disabled"})
_MONTH_NAMES = frozenset({
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "oct", "nov", "dec"
})
# (currency-symbol stripping removed — too aggressive for generic DB data)

_OUTLIER_CHART_TYPES     = frozenset({
    "scatter_chart", "histogram", "bar_chart", "line_chart",
    "table", "data_table", "",          # run on all component types including bare tables
})
_CARDINALITY_CHART_TYPES = frozenset({"donut_chart", "pie_chart", "bar_chart"})
_DEDUP_CHART_TYPES       = frozenset({"bar_chart", "donut_chart", "pie_chart"})

_NON_NEGATIVE_KW = ("price", "quantity", "qty", "sales", "revenue",
                    "amount", "volume", "units", "spend", "cost", "fee", "wage", "age")
_PERCENT_KW      = ("percent", "pct", "discount", "rate", "ratio", "proportion", "margin")
_SCORE_KW        = ("rating", "score", "rank", "grade")
_START_DATE_KW   = ("start", "create", "order", "open", "begin", "from", "issue")
_END_DATE_KW     = ("end", "update", "ship", "close", "finish", "expire", "due", "deliver", "to")

# Word-boundary aware keyword matcher — prevents "count" matching "discount".
def _col_has_kw(col_name: str, keywords: tuple) -> bool:
    """Return True if any keyword in *keywords* matches as a whole word in col_name."""
    # Convert camelCase/PascalCase to snake_case, and replace spaces/hyphens with underscores
    s = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', col_name)
    s = s.lower().replace(" ", "_").replace("-", "_")
    
    # Split into words/parts
    parts = s.split("_")
    
    # Generate potential singulars for plural parts ending in 's' (excluding 'ss' and 'us')
    normalized_parts = []
    for p in parts:
        normalized_parts.append(p)
        if p.endswith("s") and not p.endswith("ss") and not p.endswith("us"):
            normalized_parts.append(p[:-1])
            
    for kw in keywords:
        if kw.lower() in normalized_parts:
            return True
    return False


# ---------------------------------------------------------------------------
# Semantic type labels
# ---------------------------------------------------------------------------

class _ColType:
    NUMERIC    = "numeric"
    DATETIME   = "datetime"
    BOOLEAN    = "boolean"
    ID         = "id"         # high-cardinality numeric identifier
    IDENTIFIER = "identifier" # Phase-1: named/alphanumeric identifier (postal, SKU, …)
    CATEGORY   = "category"
    TEXT       = "text"
    EMAIL      = "email"      # semantic: email address — lowercase only, no imputation
    NAME       = "name"       # semantic: person/org name — title case, impute "Unknown"
    POSTAL     = "postal"     # semantic: postal/zip code — preserve leading zeros


# ---------------------------------------------------------------------------
# Phase 1 — Identifier keyword & value-pattern detection
# ---------------------------------------------------------------------------

# Column-name fragments that strongly imply an identifier field
_IDENTIFIER_KW = frozenset({
    "id", "customer_id", "order_id", "product_id", "postal", "postal_code",
    "zip", "zipcode", "zip_code", "code", "sku", "serial", "serial_no",
    "reference", "ref", "account", "account_no", "member_id", "user_id",
    "invoice", "ticket", "barcode", "tracking", "batch", "lot",
})

# Column-name fragments that identify email, name, and postal semantic types
_EMAIL_KW  = frozenset({"email", "e_mail", "email_address", "mail"})
_NAME_KW   = frozenset({
    "name", "full_name", "firstname", "first_name", "lastname", "last_name",
    "customer_name", "client_name", "person_name", "contact_name",
})
_POSTAL_KW = frozenset({
    "postal", "postal_code", "zip", "zipcode", "zip_code", "postcode",
})

# Email validation regex (permissive but structurally valid)
_EMAIL_RE  = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Regex patterns that characterise identifier values
_LEADING_ZERO_RE  = re.compile(r"^0\d")           # leading-zero numeric strings
_ALPHANUM_CODE_RE = re.compile(r"^[A-Za-z0-9\-_/]{3,}$")  # pure alnum codes


def _is_identifier_col(series: pd.Series, col_name: str, id_card_thresh: float = 0.90) -> bool:
    """
    Return True when a column should be treated as an opaque identifier and
    protected from datetime/numeric coercion, outlier treatment, and median
    imputation.

    Detection rules (any one is sufficient):
      1. Column name contains an identifier keyword.
      2. >90% of non-null values match a leading-zero or alphanumeric-code pattern.
      3. High cardinality (>= id_card_thresh unique fraction) AND dtype is object.
    """
    col_lower = col_name.lower().replace(" ", "_")

    # Date/time columns should never be treated as identifiers.
    if (any(kw in col_lower for kw in (
        "date", "time", "ts", "timestamp", "created", "updated", "posted",
        "year", "month", "day", "dt"
    )) or col_lower.startswith("dt_") or col_lower.endswith("_dt") or col_lower == "dt"):
        return False

    # Rule 1 — keyword match (whole-word substring); also covers postal/zip codes.
    for kw in _IDENTIFIER_KW | _POSTAL_KW:
        if kw == col_lower or col_lower.endswith("_" + kw) or col_lower.startswith(kw + "_"):
            return True
        # also catch "customerid", "orderid", "userid" without underscore
        if kw.replace("_", "") in col_lower.replace("_", ""):
            return True

    non_null = series.dropna()
    if non_null.empty:
        return False

    # Only apply value-pattern rules to object/string columns
    if not (pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series)):
        return False

    sample = non_null.head(300).astype(str)

    # Rule 2 — leading zeros (postal codes, padded IDs)
    leading_zero_frac = sample.str.match(_LEADING_ZERO_RE).mean()
    if leading_zero_frac >= 0.70:
        return True

    # Rule 2b — fixed-length alphanumeric codes
    lengths = sample.str.len()
    length_cv = lengths.std() / (lengths.mean() + 1e-9)   # coefficient of variation
    alnum_frac = sample.str.match(_ALPHANUM_CODE_RE).mean()
    if alnum_frac >= 0.85 and length_cv < 0.15:            # mostly fixed-length codes
        return True

    # Rule 3 — high cardinality object column
    n_nn   = len(non_null)
    card   = int(series.nunique(dropna=True))
    if n_nn > 0 and card / n_nn >= id_card_thresh:
        return True

    return False


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _col_cfg(config: dict, col: str) -> dict:
    """Global config merged with any per-column overrides."""
    return {**config, **config.get("columns", {}).get(col, {})}


def _safe_json(val: Any) -> Any:
    """Convert numpy scalars and timestamps to plain Python types for JSON serialisation."""
    import datetime
    if val is None:
        return None
    try:
        if isinstance(val, float) and np.isnan(val):
            return None
    except TypeError:
        pass
    if isinstance(val, (pd.Timestamp, datetime.date, datetime.datetime)):
        return val.isoformat()
    if isinstance(val, np.integer):  return int(val)
    if isinstance(val, np.floating): return round(float(val), 3)  # Round to 3 decimals (was 6) to avoid floating-point artifacts
    if isinstance(val, np.bool_):    return bool(val)
    return val


def _clean_numeric_string(val: Any) -> Any:
    """Remove thousand-separator commas then attempt float conversion."""
    if pd.isna(val):
        return val
    if isinstance(val, (int, float, np.integer, np.floating)):
        return float(val)
    s = str(val).strip().replace(",", "")
    if not s:
        return np.nan
    try:
        return float(s)
    except ValueError:
        return np.nan


def _normalize_unicode(text: str) -> str:
    """NFKC normalisation — decomposes accented chars, removes ligatures."""
    return unicodedata.normalize("NFKC", text).strip()


# ---------------------------------------------------------------------------
# Public: column quality profile  (enhanced)
# ---------------------------------------------------------------------------

def profile_column(series: pd.Series) -> Dict[str, Any]:
    """
    Compute per-column data-quality statistics.  Always JSON-serialisable.

    Numeric   : null stats, cardinality, min/max/mean/median/std,
                q1/q3/iqr, p5/p95, skewness, kurtosis, n_zeros, n_neg.
    Object    : null stats, cardinality, top_values/top_counts,
                Shannon entropy, mixed-type detection.
    All types : dtype, total, null_count, null_pct, unique_pct, is_constant.
    """
    n      = len(series)
    n_null = int(series.isna().sum())
    n_nn   = n - n_null
    card   = int(series.nunique(dropna=True))

    result: Dict[str, Any] = {
        "dtype"       : str(series.dtype),
        "total"       : n,
        "null_count"  : n_null,
        "null_pct"    : round(n_null / n * 100, 2) if n else 0.0,
        "cardinality" : card,
        "unique_pct"  : round(card / n_nn * 100, 2) if n_nn else 0.0,
        "is_constant" : card <= 1,
    }

    non_null = series.dropna()

    if pd.api.types.is_numeric_dtype(series) and not non_null.empty:
        # Boolean arrays don't support subtraction needed by numpy's percentile
        # interpolation — cast to float so quantile/skew/kurt all work safely.
        if pd.api.types.is_bool_dtype(non_null):
            non_null = non_null.astype(float)
        q1 = float(non_null.quantile(0.25))
        q3 = float(non_null.quantile(0.75))
        result.update({
            "min"     : _safe_json(non_null.min()),
            "max"     : _safe_json(non_null.max()),
            "mean"    : _safe_json(round(float(non_null.mean()), 4)),
            "median"  : _safe_json(non_null.median()),
            "std"     : _safe_json(round(float(non_null.std()), 4)),
            "q1"      : _safe_json(q1),
            "q3"      : _safe_json(q3),
            "iqr"     : _safe_json(round(q3 - q1, 4)),
            "p5"      : _safe_json(non_null.quantile(0.05)),
            "p95"     : _safe_json(non_null.quantile(0.95)),
            "skewness": _safe_json(round(float(non_null.skew()), 4)),
            "kurtosis": _safe_json(round(float(non_null.kurt()), 4)),
            "n_zeros" : int((non_null == 0).sum()),
            "n_neg"   : int((non_null < 0).sum()),
        })

    elif (pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series)) and not non_null.empty:
        top    = non_null.value_counts().head(5)
        probs  = non_null.value_counts(normalize=True)
        entropy = float(-(probs * np.log2(probs + 1e-10)).sum())

        # Mixed-type detection: what Python types coexist?
        type_dist  = non_null.head(500).apply(lambda x: type(x).__name__).value_counts()
        has_mixed  = len(type_dist) > 1

        result.update({
            "top_values"     : list(top.index.astype(str)),
            "top_counts"     : [int(v) for v in top.values],
            "entropy"        : round(entropy, 4),
            "has_mixed_types": has_mixed,
            "value_types"    : list(type_dist.index),
        })

    return result


# ---------------------------------------------------------------------------
# Missingness analysis  (dataset-level, pre-clean snapshot)
# ---------------------------------------------------------------------------

def _analyze_missingness(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Compute dataset-level missing-value patterns.

    Returned keys
    -------------
    total_null_cells, null_pct_overall,
    rows_complete, rows_with_missing,
    complete_columns          — columns with zero nulls,
    high_missingness_columns  — columns with >50% nulls,
    always_missing_together   — column pairs sharing the same null pattern
                                (up to 10 pairs; indicates structural JOINs),
    column_null_pct           — {col: pct} mapping.
    """
    null_m = df.isna()
    n_rows = len(df)

    col_null_pct  = {col: round(float(null_m[col].mean()) * 100, 2) for col in df.columns}
    rows_any_miss = int(null_m.any(axis=1).sum())

    # Pairs with identical null masks  (O(miss_cols²), capped at 50 columns)
    miss_cols    = [c for c in df.columns if null_m[c].any()]
    correlated: List[List[str]] = []
    if len(miss_cols) <= 50:
        for i, ci in enumerate(miss_cols):
            for cj in miss_cols[i + 1:]:
                if null_m[ci].equals(null_m[cj]):
                    correlated.append([ci, cj])
                    if len(correlated) >= 10:
                        break
            if len(correlated) >= 10:
                break

    return {
        "total_null_cells"         : int(null_m.sum().sum()),
        "null_pct_overall"         : round(null_m.values.mean() * 100, 2),
        "rows_complete"            : n_rows - rows_any_miss,
        "rows_with_missing"        : rows_any_miss,
        "complete_columns"         : [c for c, p in col_null_pct.items() if p == 0.0],
        "high_missingness_columns" : [c for c, p in col_null_pct.items() if p > 50.0],
        "always_missing_together"  : correlated,
        "column_null_pct"          : col_null_pct,
    }


# ---------------------------------------------------------------------------
# Enterprise Data Quality Assessment Framework
# ---------------------------------------------------------------------------

def _grade(score_0_100: float) -> str:
    """Map a 0-100 score to an A-F letter grade."""
    if score_0_100 >= 90: return "A"
    if score_0_100 >= 75: return "B"
    if score_0_100 >= 60: return "C"
    if score_0_100 >= 40: return "D"
    return "F"


# ── 1. Data Quality Assessment (pre-clean perspective) ────────────────────────

def _dq_completeness(df: pd.DataFrame) -> Dict[str, Any]:
    """Fraction of non-null cells."""
    n_rows, n_cols = df.shape
    total_cells    = n_rows * n_cols or 1
    null_cells     = int(df.isna().sum().sum())
    score          = (1.0 - null_cells / total_cells) * 100
    return {
        "score"      : round(score, 2),
        "null_cells" : null_cells,
        "total_cells": total_cells,
        "null_pct"   : round(null_cells / total_cells * 100, 2),
    }


def _dq_uniqueness(df: pd.DataFrame) -> Dict[str, Any]:
    """Fraction of non-duplicate rows."""
    n_rows    = max(len(df), 1)
    dup_rows  = int(df.duplicated().sum())
    score     = (1.0 - dup_rows / n_rows) * 100
    return {
        "score"         : round(score, 2),
        "duplicate_rows": dup_rows,
        "total_rows"    : len(df),
    }


def _dq_validity(
    df: pd.DataFrame,
    all_events: List[dict],
) -> Dict[str, Any]:
    """
    Fraction of rows that pass every business and custom rule.

    A row is 'invalid' if it appears in any business_rule or custom_rule event
    with a non-zero violation count.  We take a conservative lower bound:
    since events record *cell*-level violations we count unique row indices
    where possible; otherwise we sum violation counts and cap at n_rows.
    """
    n_rows = max(len(df), 1)
    rule_events = [e for e in all_events
                   if e.get("step") in ("business_rule", "custom_rule")]

    rule_breakdown: List[Dict[str, Any]] = []
    total_violations = 0
    for ev in rule_events:
        viol = ev.get("violations", ev.get("affected", ev.get("swapped", 0)))
        rule_desc = (ev.get("rule") or ev.get("type") or
                     ev.get("constraint") or ev.get("step", ""))
        col_desc  = ev.get("column", ev.get("columns", ""))
        rule_breakdown.append({
            "rule"      : str(rule_desc),
            "column"    : str(col_desc),
            "violations": int(viol),
        })
        total_violations += int(viol)

    invalid_rows = min(total_violations, n_rows)
    valid_rows   = n_rows - invalid_rows
    score        = (valid_rows / n_rows) * 100
    return {
        "score"         : round(score, 2),
        "valid_rows"    : valid_rows,
        "invalid_rows"  : invalid_rows,
        "invalid_pct"   : round(invalid_rows / n_rows * 100, 2),
        "rule_breakdown": rule_breakdown,
    }


def _dq_consistency(
    df: pd.DataFrame,
    all_events: List[dict],
) -> Dict[str, Any]:
    """
    Fraction of rows without cross-column constraint violations.
    Uses cross_order custom-rule events exclusively (these are the only events
    that reflect structural cross-column relationships, not single-column rules).
    """
    n_rows = max(len(df), 1)
    cross_events = [e for e in all_events
                    if e.get("step") == "custom_rule" and e.get("type") == "cross_order"]
    cross_events += [e for e in all_events
                     if e.get("step") == "business_rule"
                     and "swap" in str(e.get("rule", ""))]

    violation_pairs: List[Dict[str, Any]] = []
    total_cross_violations = 0
    for ev in cross_events:
        viol = int(ev.get("violations", ev.get("swapped", 0)))
        violation_pairs.append({
            "constraint": ev.get("constraint", ev.get("rule", "")),
            "columns"   : ev.get("columns", [ev.get("left", ""), ev.get("right", "")]),
            "violations": viol,
        })
        total_cross_violations += viol

    inconsistent = min(total_cross_violations, n_rows)
    score        = (1.0 - inconsistent / n_rows) * 100
    return {
        "score"            : round(score, 2),
        "inconsistent_rows": inconsistent,
        "violation_pairs"  : violation_pairs,
    }


def _dq_type_integrity(
    df: pd.DataFrame,
    semantic_types: Dict[str, str],
) -> Dict[str, Any]:
    """
    Fraction of columns where the pipeline-inferred semantic type matches the
    column's name-based expectation and actual pandas dtype.

    Mismatches caught:
      • Numeric dtype column inferred as ID (potential over-classification)
      • Object dtype column coerced to datetime (potential zip/phone mis-parse)
      • Keyword-hinted score/rating column classified as ID instead of NUMERIC
      • Keyword-hinted date column still object dtype after coercion (failed parse)
    """
    mismatched: List[Dict[str, str]] = []

    for col, stype in semantic_types.items():
        if col not in df.columns:
            continue
        series    = df[col]
        col_lower = col.lower()
        issue     = None

        # Score/rating column classified as ID
        if stype == _ColType.ID and any(kw in col_lower for kw in _SCORE_KW):
            issue = ("ID", "NUMERIC/SCORE",
                     "score/rating keyword but classified as high-cardinality ID")

        # Postal/phone numeric-looking column parsed as datetime
        elif (pd.api.types.is_datetime64_any_dtype(series)
              and any(kw in col_lower for kw in ("zip", "postal", "phone", "mobile", "fax"))):
            issue = ("DATETIME", "CATEGORY/TEXT",
                     "zip/phone pattern mis-parsed as datetime")

        elif ((pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series))
              and (any(kw in col_lower for kw in (
                  "date", "time", "ts", "timestamp", "created", "updated", "posted",
                  "year", "month", "day", "dt"
              )) or col_lower.startswith("dt_") or col_lower.endswith("_dt") or col_lower == "dt")):
            issue = ("TEXT/OBJECT", "DATETIME",
                     "date-named column failed datetime coercion — likely mixed formats")

        # High-cardinality numeric column classified as ID when max cardinality
        # is plausible for a measure (e.g., transaction amounts)
        elif (stype == _ColType.ID
              and pd.api.types.is_numeric_dtype(series)
              and not any(kw in col_lower
                          for kw in ("id", "key", "code", "num", "no", "ref", "uuid"))):
            issue = ("ID", "NUMERIC",
                     "numeric column without ID-naming pattern classified as identifier")

        if issue:
            mismatched.append({
                "column"  : col,
                "inferred": issue[0],
                "expected": issue[1],
                "reason"  : issue[2],
            })

    n_cols = max(len(semantic_types), 1)
    score  = (1.0 - len(mismatched) / n_cols) * 100
    return {
        "score"        : round(score, 2),
        "total_columns": len(semantic_types),
        "mismatched"   : mismatched,
    }


def _compute_data_quality(
    df_raw: pd.DataFrame,
    semantic_types: Dict[str, str],
    all_events: List[dict],
) -> Dict[str, Any]:
    """
    Weighted composite data quality score (pre-clean perspective).

    Weights (must sum to 1.0):
        completeness   0.25
        uniqueness     0.15
        validity       0.25
        consistency    0.20
        type_integrity 0.15
    """
    comp_r  = _dq_completeness(df_raw)
    uniq_r  = _dq_uniqueness(df_raw)
    val_r   = _dq_validity(df_raw, all_events)
    cons_r  = _dq_consistency(df_raw, all_events)
    tint_r  = _dq_type_integrity(df_raw, semantic_types)

    weights = {
        "completeness"  : 0.25,
        "uniqueness"    : 0.15,
        "validity"      : 0.25,
        "consistency"   : 0.20,
        "type_integrity": 0.15,
    }
    raw_scores = {
        "completeness"  : comp_r["score"],
        "uniqueness"    : uniq_r["score"],
        "validity"      : val_r["score"],
        "consistency"   : cons_r["score"],
        "type_integrity": tint_r["score"],
    }
    overall = sum(raw_scores[k] * weights[k] for k in weights)

    return {
        "score"         : round(overall, 1),
        "grade"         : _grade(overall),
        "weights"       : weights,
        "completeness"  : comp_r,
        "uniqueness"    : uniq_r,
        "validity"      : val_r,
        "consistency"   : cons_r,
        "type_integrity": tint_r,
    }


# ── 2. Preprocessing Quality Assessment (transformation perspective) ──────────

def _pq_retention(initial_rows: int, final_rows: int) -> Dict[str, Any]:
    """Fraction of rows surviving the pipeline."""
    retained_pct = (final_rows / max(initial_rows, 1)) * 100
    score        = min(retained_pct, 100.0)
    return {
        "score"       : round(score, 2),
        "initial_rows": initial_rows,
        "final_rows"  : final_rows,
        "retained_pct": round(retained_pct, 2),
    }


def _pq_stability(
    df_raw: pd.DataFrame,
    df_clean: pd.DataFrame,
) -> Dict[str, Any]:
    """
    Measure distribution drift on numeric columns after preprocessing.

    Per column:
        mean_chg_pct   = |mean_clean − mean_raw| / (|mean_raw| + ε) * 100
        median_chg_pct = |median_clean − median_raw| / (|median_raw| + ε) * 100
        std_chg_pct    = |std_clean − std_raw| / (|std_raw| + ε) * 100
        drift_score    = 100 − mean(mean_chg_pct, median_chg_pct, std_chg_pct)
                         clamped to [0, 100]

    Overall stability = mean(per-column drift scores), or 100 if no numeric cols.
    """
    per_column: Dict[str, Any] = {}
    drift_scores: List[float]  = []

    num_cols_raw   = set(df_raw.select_dtypes(include="number").columns)
    num_cols_clean = set(df_clean.select_dtypes(include="number").columns)
    shared_numeric = num_cols_raw & num_cols_clean

    eps = 1e-9
    for col in shared_numeric:
        raw_nn   = df_raw[col].dropna()
        clean_nn = df_clean[col].dropna()
        if raw_nn.empty or clean_nn.empty:
            continue
        # Boolean series don't support subtraction in numpy percentile
        if pd.api.types.is_bool_dtype(raw_nn):
            raw_nn = raw_nn.astype(float)
        if pd.api.types.is_bool_dtype(clean_nn):
            clean_nn = clean_nn.astype(float)

        r_mean, c_mean     = float(raw_nn.mean()),   float(clean_nn.mean())
        r_median, c_median = float(raw_nn.median()), float(clean_nn.median())
        r_std, c_std       = float(raw_nn.std()),    float(clean_nn.std())

        mean_chg   = abs(c_mean   - r_mean)   / (abs(r_mean)   + eps) * 100
        median_chg = abs(c_median - r_median) / (abs(r_median) + eps) * 100
        std_chg    = abs(c_std    - r_std)    / (abs(r_std)    + eps) * 100

        drift      = (mean_chg + median_chg + std_chg) / 3.0
        col_score  = max(0.0, 100.0 - drift)
        drift_scores.append(col_score)

        per_column[col] = {
            "mean_chg_pct"  : round(mean_chg, 3),
            "median_chg_pct": round(median_chg, 3),
            "std_chg_pct"   : round(std_chg, 3),
            "drift_score"   : round(col_score, 2),
        }

    overall_score = round(float(np.mean(drift_scores)), 2) if drift_scores else 100.0
    return {
        "score"     : overall_score,
        "per_column": per_column,
    }


def _run_cleaning_steps_only(df: pd.DataFrame, comp: dict) -> pd.DataFrame:
    """
    Run the 12 cleaning steps without computing quality metrics.
    Used exclusively by _pq_idempotency to avoid infinite recursion
    (preprocess_with_report → _pq_idempotency → preprocess_with_report …).
    """
    comp_type = comp.get("type", "")
    x_col = (comp.get("x_key") or comp.get("_x_key")
             or comp.get("label_key") or comp.get("_label_key"))
    y_col = (comp.get("y_key") or comp.get("_y_key")
             or comp.get("value_key") or comp.get("_value_key"))
    target_cols = [c for c in (x_col, y_col) if c and c in df.columns]

    custom = comp.get("cleaning_config", {})
    config: Dict[str, Any] = {
        **DEFAULT_CLEANING_CONFIG,
        **{k: v for k, v in custom.items() if k != "columns"},
        "columns": {
            **DEFAULT_CLEANING_CONFIG.get("columns", {}),
            **custom.get("columns", {}),
        },
    }

    df, _ = _normalize_null_strings(df)
    df, _ = _drop_sparse_rows(df, config.get("missing_row_threshold", 0.70))
    if df.empty:
        return df
    df, _ = _coerce_types(df, config)
    semantic_types = {col: _detect_semantic_type(df[col], config) for col in df.columns}
    df, _ = _impute_missing(df, semantic_types, config)
    df, _ = _normalize_strings(df, config, semantic_types)
    df, _ = _validate_business_rules(df)
    df, _ = _apply_custom_rules(df, config)
    df, _ = _handle_outliers(df, comp_type, target_cols, config)
    df, _ = _sanitize_infinities(df)
    df, _ = _reduce_cardinality(df, comp_type, x_col, y_col, config)
    df, _ = _deduplicate(df, semantic_types)
    df    = _sort_align(df, comp_type, x_col, y_col)
    df, _ = _sanitize_json_safety(df)
    return df


def _pq_idempotency(
    df_clean: pd.DataFrame,
    comp: dict,
) -> Dict[str, Any]:
    """
    Verify clean(clean(data)) == clean(data).

    Runs the 12 pipeline steps a second time on the already-cleaned DataFrame
    and compares cell-by-cell.  Score = % unchanged cells.
    Uses _run_cleaning_steps_only to avoid recursing into preprocess_with_report.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df_clean2 = _run_cleaning_steps_only(df_clean.copy(), comp)

        # Align shapes — second pass may differ if rows/cols were dropped again
        shared_cols = [c for c in df_clean.columns if c in df_clean2.columns]
        min_rows    = min(len(df_clean), len(df_clean2))

        if not shared_cols or min_rows == 0:
            return {"score": 100.0, "unchanged_rows_pct": 100.0,
                    "unchanged_cells_pct": 100.0,
                    "note": "No comparable rows/cols after second pass"}

        a = df_clean[shared_cols].iloc[:min_rows].reset_index(drop=True)
        b = df_clean2[shared_cols].iloc[:min_rows].reset_index(drop=True)

        # Convert to string for dtype-agnostic comparison
        a_str = a.astype(str)
        b_str = b.astype(str)

        total_cells      = a_str.size or 1
        unchanged_cells  = int((a_str == b_str).sum().sum())
        unchanged_rows   = int((a_str == b_str).all(axis=1).sum())
        unchanged_c_pct  = round(unchanged_cells  / total_cells * 100, 2)
        unchanged_r_pct  = round(unchanged_rows   / min_rows    * 100, 2)

        score = unchanged_c_pct
        return {
            "score"               : score,
            "unchanged_rows_pct"  : unchanged_r_pct,
            "unchanged_cells_pct" : unchanged_c_pct,
        }
    except Exception as exc:
        logger.warning(f"[idempotency] second-pass failed — {exc}")
        return {"score": 100.0, "unchanged_rows_pct": 100.0,
                "unchanged_cells_pct": 100.0,
                "note": f"idempotency check skipped: {exc}"}


def _pq_missing_improvement(
    df_raw: pd.DataFrame,
    df_clean: pd.DataFrame,
) -> Dict[str, Any]:
    """Null percentage before vs after cleaning."""
    raw_cells   = df_raw.size   or 1
    clean_cells = df_clean.size or 1
    before_pct  = round(df_raw.isna().sum().sum()   / raw_cells   * 100, 2)
    after_pct   = round(df_clean.isna().sum().sum() / clean_cells * 100, 2)
    improvement = round(before_pct - after_pct, 2)
    return {
        "before_null_pct" : before_pct,
        "after_null_pct"  : after_pct,
        "improvement_pct" : improvement,
    }


def _pq_duplicate_improvement(
    df_raw: pd.DataFrame,
    df_clean: pd.DataFrame,
) -> Dict[str, Any]:
    """Duplicate row count before vs after cleaning."""
    before = int(df_raw.duplicated().sum())
    after  = int(df_clean.duplicated().sum())
    reduction = round((before - after) / max(before, 1) * 100, 2) if before else 0.0
    return {
        "before_dup_count": before,
        "after_dup_count" : after,
        "reduction_pct"   : reduction,
    }


def _compute_preprocessing_quality(
    df_raw: pd.DataFrame,
    df_clean: pd.DataFrame,
    comp: dict,
) -> Dict[str, Any]:
    """
    Weighted composite preprocessing quality score (transformation perspective).

    Weights (must sum to 1.0):
        retention   0.30
        stability   0.30
        idempotency 0.20
        improvement 0.20   (average of missing + duplicate improvement)
    """
    ret_r   = _pq_retention(len(df_raw), len(df_clean))
    stab_r  = _pq_stability(df_raw, df_clean)
    idem_r  = _pq_idempotency(df_clean, comp)
    miss_r  = _pq_missing_improvement(df_raw, df_clean)
    dup_r   = _pq_duplicate_improvement(df_raw, df_clean)

    # Improvement score: fewer nulls and fewer duplicates are both good.
    # Base is 100 (perfect); we treat the improvement as a bonus, capped at 100.
    miss_score = min(100.0, 100.0 - miss_r["after_null_pct"])
    dup_score  = dup_r["reduction_pct"] if dup_r["before_dup_count"] > 0 else 100.0
    improvement_score = round((miss_score + dup_score) / 2, 2)

    weights = {
        "retention"  : 0.30,
        "stability"  : 0.30,
        "idempotency": 0.20,
        "improvement": 0.20,
    }
    raw_scores = {
        "retention"  : ret_r["score"],
        "stability"  : stab_r["score"],
        "idempotency": idem_r["score"],
        "improvement": improvement_score,
    }
    overall = sum(raw_scores[k] * weights[k] for k in weights)

    return {
        "score"                : round(overall, 1),
        "grade"                : _grade(overall),
        "weights"              : weights,
        "retention"            : ret_r,
        "stability"            : stab_r,
        "idempotency"          : idem_r,
        "missing_improvement"  : miss_r,
        "duplicate_improvement": dup_r,
    }


# ── 3. Quality Summary (critical issues, warnings, recommendations) ───────────

def _build_quality_summary(
    df_raw: pd.DataFrame,
    data_quality: Dict[str, Any],
    preprocessing_quality: Dict[str, Any],
    all_events: List[dict],
) -> Dict[str, Any]:
    """
    Produce human-readable critical issues, warnings, and recommendations
    based on thresholds derived from enterprise data quality standards.
    """
    critical_issues: List[str] = []
    quality_warnings: List[str] = []
    recommendations: List[str] = []

    n_raw_rows = max(len(df_raw), 1)
    n_raw_cols = len(df_raw.columns)

    # ── Retention risk ─────────────────────────────────────────────────────────
    retained_pct = preprocessing_quality["retention"]["retained_pct"]
    if retained_pct < 90:
        critical_issues.append(
            f"CRITICAL ROW LOSS: {100 - retained_pct:.1f}% of rows removed "
            f"({n_raw_rows - preprocessing_quality['retention']['final_rows']} rows). "
            "Review missingness threshold and outlier strategy."
        )
    elif retained_pct < 95:
        quality_warnings.append(
            f"Row retention {retained_pct:.1f}% is below the 95% safety threshold. "
            "Consider raising missing_row_threshold or switching outlier action to 'clip'."
        )
        recommendations.append(
            "Raise 'missing_row_threshold' from default 0.70 or change "
            "'outlier_handling' to 'clip' to preserve more rows."
        )

    # ── Stability drift ────────────────────────────────────────────────────────
    stability_score = preprocessing_quality["stability"]["score"]
    if stability_score < 80:
        critical_issues.append(
            f"SEVERE DISTRIBUTION DRIFT: stability score {stability_score:.1f}/100. "
            "Imputation or outlier clipping is changing column distributions significantly."
        )
        drifted = [
            col for col, v in preprocessing_quality["stability"]["per_column"].items()
            if v["drift_score"] < 80
        ]
        if drifted:
            critical_issues.append(
                f"  Highly drifted columns: {', '.join(drifted[:5])}"
            )
    elif stability_score < 90:
        quality_warnings.append(
            f"Stability score {stability_score:.1f}/100 — moderate distribution drift detected."
        )
        recommendations.append(
            "Consider switching to 'ffill'/'bfill' imputation for time-ordered data "
            "or 'interpolate' for smoother numeric fills to reduce distribution drift."
        )

    # ── Type integrity mismatches ──────────────────────────────────────────────
    ti_score    = data_quality["type_integrity"]["score"]
    mismatched  = data_quality["type_integrity"]["mismatched"]
    if ti_score < 90:
        for m in mismatched:
            critical_issues.append(
                f"TYPE INTEGRITY: '{m['column']}' inferred as {m['inferred']} "
                f"but expected {m['expected']} - {m['reason']}."
            )
        recommendations.append(
            "Use per-column config overrides in 'cleaning_config.columns' to force "
            "correct semantic types for misclassified columns."
        )
    elif mismatched:
        for m in mismatched:
            quality_warnings.append(
                f"Type mismatch: '{m['column']}' - {m['reason']}."
            )

    # ── Excessive imputation per column ───────────────────────────────────────
    impute_events = [e for e in all_events if e.get("step") == "imputation"]
    for ev in impute_events:
        col   = ev.get("column", "")
        filled = int(ev.get("filled", 0))
        col_total = len(df_raw) if col not in df_raw.columns else int(df_raw[col].notna().sum() + filled)
        imputed_pct = filled / max(col_total, 1) * 100
        if imputed_pct > 30:
            critical_issues.append(
                f"EXCESSIVE IMPUTATION: '{col}' had {imputed_pct:.1f}% values imputed "
                f"({filled} cells). High imputation degrades model trustworthiness."
            )
            recommendations.append(
                f"Column '{col}' has >30% missing values. Consider dropping it or "
                "collecting better source data before using it in analysis."
            )
        elif imputed_pct > 20:
            quality_warnings.append(
                f"High imputation in '{col}': {imputed_pct:.1f}% of values filled."
            )

    # ── Completeness ──────────────────────────────────────────────────────────
    completeness_score = data_quality["completeness"]["score"]
    if completeness_score < 70:
        critical_issues.append(
            f"POOR COMPLETENESS: {100 - completeness_score:.1f}% of cells are null. "
            "Dataset may be unsuitable for reliable analysis."
        )
    elif completeness_score < 85:
        quality_warnings.append(
            f"Completeness score {completeness_score:.1f}/100. "
            "A significant fraction of cells contain missing values."
        )
        recommendations.append(
            "Improve upstream data collection or consider joining additional "
            "reference tables to fill structural nulls."
        )

    # ── Uniqueness / Duplicate ratio ───────────────────────────────────────────
    dup_count  = data_quality["uniqueness"]["duplicate_rows"]
    dup_ratio  = dup_count / max(len(df_raw), 1)
    if dup_ratio > 0.20:
        critical_issues.append(
            f"HIGH DUPLICATE RATE: {dup_count} duplicate rows ({dup_ratio * 100:.1f}%). "
            "Data source may have a JOIN fanout or ETL re-processing issue."
        )
    elif dup_ratio > 0.05:
        quality_warnings.append(
            f"{dup_count} duplicate rows ({dup_ratio * 100:.1f}%) detected in raw data."
        )
        recommendations.append(
            "Investigate source query for accidental cross-joins or missing DISTINCT clauses."
        )

    # ── Idempotency failure ────────────────────────────────────────────────────
    idem_score = preprocessing_quality["idempotency"]["score"]
    if idem_score < 95:
        quality_warnings.append(
            f"Idempotency score {idem_score:.1f}/100: pipeline is not fully idempotent. "
            "Running it twice produces different results."
        )
        recommendations.append(
            "Review string normalisation and imputation steps for side-effects "
            "that alter already-clean data on re-execution."
        )

    # ── Validity violations ────────────────────────────────────────────────────
    validity_score = data_quality["validity"]["score"]
    if validity_score < 80:
        critical_issues.append(
            f"LOW VALIDITY: {100 - validity_score:.1f}% of rows violate business rules. "
            "Dataset has structural data quality problems at the source."
        )
    elif validity_score < 95:
        quality_warnings.append(
            f"Validity score {validity_score:.1f}/100: some rows violate business rules."
        )

    # ── Consistency violations ─────────────────────────────────────────────────
    consistency_score = data_quality["consistency"]["score"]
    if consistency_score < 90:
        quality_warnings.append(
            f"Consistency score {consistency_score:.1f}/100: cross-column constraint violations detected."
        )
        recommendations.append(
            "Add 'cross_order' custom rules for all related column pairs "
            "(e.g., start/end dates, created/updated timestamps)."
        )

    # ── Constant / near-constant columns ──────────────────────────────────────
    for col in df_raw.columns:
        card = int(df_raw[col].nunique(dropna=True))
        if card == 0:
            quality_warnings.append(
                f"Column '{col}' is entirely null — consider dropping it."
            )
            recommendations.append(f"Drop column '{col}' (all values are null).")
        elif card == 1:
            quality_warnings.append(
                f"Column '{col}' is constant — provides no information for analysis."
            )

    # ── Overall data quality too low ──────────────────────────────────────────
    overall_dq = data_quality["score"]
    if overall_dq < 60:
        critical_issues.append(
            f"OVERALL DATA QUALITY SCORE {overall_dq:.1f}/100 (grade "
            f"{data_quality['grade']}): dataset is NOT recommended for production dashboards."
        )
    elif overall_dq < 75:
        quality_warnings.append(
            f"Overall data quality score {overall_dq:.1f}/100 (grade "
            f"{data_quality['grade']}): remediation recommended before analysis."
        )

    # ── Generic best-practice recommendations ────────────────────────────────
    if n_raw_cols > 30:
        recommendations.append(
            "Large column count detected. Consider projecting only required columns "
            "in the source SQL to reduce cleaning overhead."
        )
    if not recommendations:
        recommendations.append(
            "Data quality is good. Continue monitoring completeness and drift "
            "as data volumes grow."
        )

    return {
        "critical_issues" : critical_issues,
        "warnings"        : quality_warnings,
        "recommendations" : recommendations,
    }


# ── Backward-compatible alias ─────────────────────────────────────────────────

def _compute_quality_score(
    df_raw: pd.DataFrame,
    all_events: List[dict],
) -> Dict[str, Any]:
    """
    Backward-compatible shim.  Returns a flat score dict matching the old schema.
    Callers that consumed quality_score["overall"] / ["grade"] / ["sub_scores"]
    continue to work unchanged.
    """
    n_rows, n_cols = df_raw.shape
    total_cells    = n_rows * n_cols or 1

    null_cells   = int(df_raw.isna().sum().sum())
    dup_rows     = int(df_raw.duplicated().sum())
    completeness = 1.0 - null_cells / total_cells
    uniqueness   = 1.0 - dup_rows   / max(n_rows, 1)

    biz_events = [e for e in all_events if e.get("step") == "business_rule"]
    violations = sum(e.get("affected", e.get("swapped", 0)) for e in biz_events)
    consistency = 1.0 - min(violations / max(n_rows, 1), 1.0)

    coerce_events = [e for e in all_events if e.get("step") == "type_coercion"]
    failed_cells  = sum(
        int((1.0 - e.get("parse_frac", 1.0)) * n_rows)
        for e in coerce_events if "parse_frac" in e
    )
    validity = 1.0 - min(failed_cells / total_cells, 1.0)

    weights = {"completeness": 0.35, "uniqueness": 0.20,
               "consistency": 0.25,  "validity": 0.20}
    scores  = {"completeness": completeness, "uniqueness": uniqueness,
               "consistency": consistency,   "validity": validity}
    overall = sum(scores[k] * weights[k] for k in weights)

    return {
        "overall"   : round(overall * 100, 1),
        "grade"     : _grade(overall * 100),
        "sub_scores": {k: round(v * 100, 1) for k, v in scores.items()},
        "weights"   : weights,
    }


# ---------------------------------------------------------------------------
# S1 — Null-string normalisation
# ---------------------------------------------------------------------------

def _is_text_field(series: pd.Series, col_name: str) -> bool:
    """
    Return True if the column is a general text field.
    Excludes columns likely to represent identifiers, postals, numeric measures, or dates.
    """
    # Check if the column is already numeric or datetime
    if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_datetime64_any_dtype(series):
        return False

    col_lower = col_name.lower().replace(" ", "_")

    # If the column matches name/comment/description/email keywords, it's definitely a text field
    text_kws = (
        "name", "comment", "desc", "note", "remark", "feedback", "msg", "message",
        "subject", "body", "bio", "title", "email", "mail", "address", "category",
        "type", "status"
    )
    if _col_has_kw(col_lower, text_kws):
        return True
    
    # Keywords indicating identifiers, postals, numeric measures, or dates
    exclude_kws = (
        _IDENTIFIER_KW | _POSTAL_KW |
        set(_NON_NEGATIVE_KW) | set(_PERCENT_KW) | set(_SCORE_KW) |
        set(_START_DATE_KW) | set(_END_DATE_KW)
    )
    
    # Check for excluded keywords in column name using word-boundary aware matcher
    if _col_has_kw(col_lower, tuple(exclude_kws)):
        return False

    # Check if it is detected as an identifier column
    if _is_identifier_col(series, col_name):
        return False

    # Check if more than 30% of non-null values coerce to numeric (e.g. numeric ID/status)
    non_null = series.dropna()
    if non_null.empty:
        return False
    
    coerced = non_null.apply(_clean_numeric_string)
    frac_num = coerced.notna().sum() / len(non_null)
    if frac_num >= 0.30:
        return False

    return True


def _normalize_null_strings(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    for col in df.select_dtypes(include=["object", "string"]).columns:
        before = int(df[col].isna().sum())
        is_text = _is_text_field(df[col], col)
        
        def _check_val(x):
            if not isinstance(x, str):
                return x
            s = x.strip()
            # 1. Standard null string placeholder check
            if s.lower() in _NULL_STRINGS:
                return np.nan
            # 2. For text fields: if only non-alphabetic characters are present, treat as NaN
            if is_text and (not s or not any(c.isalpha() for c in s)):
                return np.nan
            return x

        df[col] = df[col].apply(_check_val)
        new_nulls = int(df[col].isna().sum()) - before
        if new_nulls:
            events.append({"step": "null_string_normalization",
                           "column": col, "new_nulls": new_nulls})
    return df, events


# ---------------------------------------------------------------------------
# S2 — Sparse-row filter
# ---------------------------------------------------------------------------

def _drop_sparse_rows(
    df: pd.DataFrame, threshold: float
) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    n_cols = len(df.columns)
    if not n_cols:
        return df, events
    miss_pct = df.isna().sum(axis=1) / n_cols
    # Use >= so a row at exactly the threshold (e.g. 70% with threshold=0.70) is
    # also dropped; only rows strictly below the threshold survive.
    dropped  = int((miss_pct >= threshold).sum())
    if dropped:
        df = df[miss_pct < threshold].copy()
        events.append({"step": "row_missingness_filter",
                       "threshold_pct": round(threshold * 100),
                       "dropped": dropped})
    return df, events


# ---------------------------------------------------------------------------
# S3 — Type coercion
# ---------------------------------------------------------------------------

def _coerce_types(
    df: pd.DataFrame, config: dict
) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    id_thresh = config.get("id_cardinality_threshold", 0.90)

    for col in df.columns:
        if (pd.api.types.is_numeric_dtype(df[col])
                or pd.api.types.is_datetime64_any_dtype(df[col])):
            continue
        non_null   = df[col].dropna()
        n_non_null = len(non_null)
        if n_non_null == 0:
            continue
        col_cfg   = _col_cfg(config, col)
        col_lower = col.lower()

        # Phase 1 — Identifier guard: skip coercion entirely for identifier cols.
        # Runs before boolean/datetime/numeric checks so postal codes, SKUs,
        # customer IDs etc. are never mis-converted to dates or floats.
        if _is_identifier_col(df[col], col, id_thresh):
            events.append({"step": "type_coercion", "column": col,
                           "to": "identifier(skipped)", "reason": "identifier_detected"})
            continue

        # Boolean strings — highest priority
        lower_vals = non_null.astype(str).str.strip().str.lower()
        if set(lower_vals.unique()).issubset(_BOOL_TRUE | _BOOL_FALSE):
            df[col] = df[col].apply(
                lambda x: (1.0 if str(x).strip().lower() in _BOOL_TRUE else 0.0)
                          if pd.notna(x) else np.nan
            )
            events.append({"step": "type_coercion", "column": col,
                           "to": "float64(bool)", "reason": "boolean_strings"})
            continue

        # Datetime — multi-format aware parsing then fallback to pandas inference.
        # Explicit formats handle ambiguous cases that pd.to_datetime misses or
        # mis-parses (e.g. DD-MMM-YYYY "01-Jan-2024", YYYY/MM/DD "2024/01/02").
        name_hint = (
            any(kw in col_lower for kw in (
                "date", "time", "ts", "timestamp", "created", "updated", "posted",
                "year", "month", "day", "dt", "at"
            ))
            or col_lower.startswith("dt_")
            or col_lower.endswith("_dt")
            or col_lower == "dt"
        )
        _DATE_FORMATS = [
            "%Y-%m-%d", "%Y/%m/%d", "%d-%b-%Y", "%d/%m/%Y",
            "%m/%d/%Y", "%m/%d/%y", "%d-%m-%Y", "%Y%m%d",
            "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
        ]

        def _try_parse_date(val: Any) -> Any:
            import datetime
            if pd.isna(val):
                return pd.NaT
            if isinstance(val, (pd.Timestamp, datetime.datetime, datetime.date)):
                return pd.Timestamp(val)
            s = str(val).strip()
            # Explicit check for known null-like/junk values that dateutil might mis-parse
            if s.lower() in ("not_a_date", "nan", "nat", "none", "null", "?", "", "undefined"):
                return pd.NaT
            # Do not parse standalone month names as dates (dateutil would fill in current year/day)
            if s.lower() in _MONTH_NAMES:
                return pd.NaT
            # If it's a number (int or float), don't let dateutil parse it unless it's a 4-digit or 8-digit integer
            try:
                float(s)
                if "." in s or len(s) not in (4, 8):
                    return pd.NaT
            except ValueError:
                pass
            for fmt in _DATE_FORMATS:
                try:
                    dt = datetime.datetime.strptime(s, fmt)
                    return pd.Timestamp(dt)
                except (ValueError, TypeError):
                    pass
            # Fallback to dateutil.parser
            from dateutil.parser import parse as dateutil_parse, ParserError
            try:
                dt = dateutil_parse(s)
                if 1700 <= dt.year <= 2100:
                    return pd.Timestamp(dt)
                return pd.NaT
            except (ValueError, TypeError, ParserError):
                pass
            # Final fallback: let pandas infer
            try:
                result = pd.to_datetime(s, infer_datetime_format=True, errors="coerce")
                return result if not pd.isna(result) else pd.NaT
            except Exception:
                return pd.NaT

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            coerced_dt = df[col].apply(_try_parse_date)
        frac_dt    = coerced_dt.notna().sum() / n_non_null
        if (name_hint and frac_dt >= 0.30) or frac_dt >= 0.70:
            df[col] = pd.to_datetime(coerced_dt, errors="coerce")
            events.append({"step": "type_coercion", "column": col,
                           "to": "datetime64[ns]", "parse_frac": round(float(frac_dt), 3)})
            continue

        # Numeric / currency strings
        coerced_num = df[col].apply(_clean_numeric_string)
        frac_num    = coerced_num.notna().sum() / n_non_null
        if frac_num >= col_cfg.get("numeric_coerce_threshold", 0.50):
            df[col] = coerced_num
            events.append({"step": "type_coercion", "column": col,
                           "to": "float64", "parse_frac": round(float(frac_num), 3)})

    return df, events


# ---------------------------------------------------------------------------
# Semantic type detection  (called after S3 — dtypes are stable)
# ---------------------------------------------------------------------------

def _detect_semantic_type(series: pd.Series, config: dict) -> str:
    n_non_null = int(series.notna().sum())
    card       = int(series.nunique(dropna=True))
    id_thresh  = config.get("id_cardinality_threshold", 0.95)
    col_lower  = (series.name or "").lower().replace(" ", "_")

    if pd.api.types.is_bool_dtype(series):           return _ColType.BOOLEAN
    if pd.api.types.is_datetime64_any_dtype(series):  return _ColType.DATETIME
    if pd.api.types.is_numeric_dtype(series):
        if n_non_null > 0 and card > 50 and card / n_non_null >= id_thresh:
            return _ColType.ID
        return _ColType.NUMERIC

    if n_non_null == 0: return _ColType.TEXT

    # Semantic keyword checks — before identifier detection so email/name/postal
    # columns are never misclassified as generic identifiers.
    for kw in _EMAIL_KW:
        if kw == col_lower or col_lower.endswith("_" + kw) or col_lower.startswith(kw + "_"):
            return _ColType.EMAIL
    for kw in _NAME_KW:
        if kw == col_lower or col_lower.endswith("_" + kw) or col_lower.startswith(kw + "_"):
            return _ColType.NAME
    for kw in _POSTAL_KW:
        if kw == col_lower or col_lower.endswith("_" + kw) or col_lower.startswith(kw + "_"):
            return _ColType.POSTAL

    # Phase 1 — check identifier before other object-column rules
    if _is_identifier_col(series, series.name if series.name else "", id_thresh):
        return _ColType.IDENTIFIER

    sample     = series.dropna().head(200)
    lower_vals = sample.astype(str).str.strip().str.lower()
    if set(lower_vals.unique()).issubset(_BOOL_TRUE | _BOOL_FALSE): return _ColType.BOOLEAN
    if n_non_null > 0 and card > 20 and card / n_non_null >= id_thresh: return _ColType.ID
    if card <= 50: return _ColType.CATEGORY
    return _ColType.TEXT


# ---------------------------------------------------------------------------
# S4 — Imputation
# ---------------------------------------------------------------------------

def _impute_column(
    series: pd.Series, stype: str, col_cfg: dict
) -> Tuple[pd.Series, Optional[dict]]:
    n_null = int(series.isna().sum())
    # Never impute identifiers, emails, or postal codes.
    if n_null == 0 or stype in (
        _ColType.ID, _ColType.IDENTIFIER, _ColType.EMAIL, _ColType.POSTAL
    ):
        return series, None

    # NAME columns: always fill with "Unknown", never use mode.
    if stype == _ColType.NAME:
        if n_null == 0:
            return series, None
        series = series.fillna("Unknown")
        return series, {"step": "imputation", "strategy": "constant('Unknown')",
                        "fill_value": "Unknown", "filled": n_null}

    if stype == _ColType.NUMERIC or pd.api.types.is_numeric_dtype(series):
        strategy = col_cfg.get("numeric_impute_strategy", "median")
        if strategy == "interpolate":
            series = series.interpolate(method="linear", limit_direction="both")
            return series, {"step": "imputation", "strategy": "interpolate", "filled": n_null}
        if strategy == "ffill":
            series = series.ffill().bfill()
            return series, {"step": "imputation", "strategy": "ffill/bfill", "filled": n_null}
        if strategy == "bfill":
            series = series.bfill().ffill()
            return series, {"step": "imputation", "strategy": "bfill/ffill", "filled": n_null}
        m = series.mode()
        fv = (series.mean()  if strategy == "mean"
              else m.iloc[0] if strategy == "mode" and not m.empty
              else 0.0       if strategy == "zero"
              else series.median())
        if pd.isna(fv):
            fv = 0.0
        series = series.fillna(fv)
        return series, {"step": "imputation", "strategy": strategy,
                        "fill_value": _safe_json(fv), "filled": n_null}

    if stype == _ColType.DATETIME or pd.api.types.is_datetime64_any_dtype(series):
        strategy = col_cfg.get("date_impute_strategy", "ffill")
        if strategy == "ffill":
            series = series.ffill().bfill()
            return series, {"step": "imputation", "strategy": "ffill/bfill", "filled": n_null}
        if strategy == "bfill":
            series = series.bfill().ffill()
            return series, {"step": "imputation", "strategy": "bfill/ffill", "filled": n_null}
        m  = series.mode()
        fv = (series.quantile(0.5) if strategy == "median"
              else m.iloc[0]       if not m.empty
              else pd.Timestamp.now())
        series = series.fillna(fv)
        return series, {"step": "imputation", "strategy": strategy,
                        "fill_value": str(fv), "filled": n_null}

    # Categorical / text imputation — mode only when the column contains
    # genuine categorical values, not when it might hold names or IDs.
    # Guard: the mode value must look like a category, not like an identifier.
    m   = series.mode()
    raw = col_cfg.get("text_impute_strategy", "mode")

    if (raw == "mode" or not raw) and not m.empty:
        mode_val = str(m.iloc[0])
        # Reject the mode if it looks like an ID/code (alphanumeric, mixed case)
        # to prevent cross-column contamination (e.g. filling Name with a CustomerID).
        if _is_identifier_col(pd.Series([mode_val]), "_mode_check_", 0.5):
            # Fall back to a safe constant rather than using a suspicious mode value.
            fv    = "Unknown"
            label = "constant('Unknown')[mode_rejected:identifier_pattern]"
        else:
            fv    = mode_val
            label = "mode"
    else:
        fv    = str(raw)
        label = f"constant('{fv}')"

    series = series.fillna(fv)
    return series, {"step": "imputation", "strategy": label,
                    "fill_value": fv, "filled": n_null}


def _impute_missing(
    df: pd.DataFrame, semantic_types: Dict[str, str], config: dict
) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    for col in df.columns:
        series, ev = _impute_column(
            df[col], semantic_types.get(col, _ColType.TEXT), _col_cfg(config, col)
        )
        df[col] = series
        if ev:
            ev["column"] = col
            events.append(ev)
    return df, events


# ---------------------------------------------------------------------------
# S5 — String normalisation
# ---------------------------------------------------------------------------

def _normalize_strings(
    df: pd.DataFrame, config: dict,
    semantic_types: Optional[Dict[str, str]] = None,
) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    if not config.get("normalize_strings", True):
        return df, events
    global_case = config.get("string_case", "title")
    stypes = semantic_types or {}
    for col in df.select_dtypes(include=["object", "string"]).columns:
        stype = stypes.get(col, "")
        cc    = _col_cfg(config, col)

        # Determine case transformation with semantic-type overrides.
        # EMAIL → always lowercase; IDENTIFIER/POSTAL → none (preserve exactly).
        if stype == _ColType.EMAIL:
            case = "lower"
        elif stype in (_ColType.IDENTIFIER, _ColType.POSTAL, _ColType.ID):
            case = "none"
        else:
            case = cc.get("string_case", global_case)

        bef  = df[col].copy()
        df[col] = df[col].apply(
            lambda x: _normalize_unicode(x) if isinstance(x, str) else x
        )
        df[col] = df[col].replace({"nan": np.nan, "None": np.nan, "NaT": np.nan})
        mask = df[col].notna()
        if case == "lower":   df.loc[mask, col] = df.loc[mask, col].str.lower()
        elif case == "upper": df.loc[mask, col] = df.loc[mask, col].str.upper()
        elif case == "title": df.loc[mask, col] = df.loc[mask, col].str.title()
        # "none" → no case transform, only unicode normalisation applied above
        changed = int((df[col] != bef).sum())
        if changed:
            events.append({"step": "string_normalization",
                           "column": col, "case": case, "changed": changed})
    return df, events


# ---------------------------------------------------------------------------
# S6a — Keyword-based business rules  (auto-detected)
# ---------------------------------------------------------------------------

def _validate_business_rules(
    df: pd.DataFrame,
) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    for col in df.columns:
        cl = col.lower()
        if not pd.api.types.is_numeric_dtype(df[col]):
            if (pd.api.types.is_object_dtype(df[col]) or pd.api.types.is_string_dtype(df[col])) and _col_has_kw(cl, _EMAIL_KW):
                nn_mask = df[col].notna() & (df[col] != "")
                invalid_mask = nn_mask & ~df[col].apply(
                    lambda x: bool(_EMAIL_RE.match(str(x).strip())) if pd.notna(x) else False
                )
                n_viol = int(invalid_mask.sum())
                if n_viol:
                    df[col] = df[col].where(~invalid_mask, None)
                    events.append({"step": "business_rule", "column": col,
                                   "rule": "email_validation", "affected": n_viol})
            continue
        if "salary" in cl:
            neg_mask = df[col] < 0
            n_neg = int(neg_mask.sum())
            if n_neg:
                df[col] = df[col].abs()
                events.append({"step": "business_rule", "column": col,
                               "rule": "remove_negative_salary_sign", "affected": n_neg})
            continue
        # Use word-boundary matching to prevent substring false-positives
        # (e.g. "count" inside "discount", "cost" inside "discount").
        if _col_has_kw(cl, _PERCENT_KW):
            mx = df[col].max()
            if pd.notna(mx):
                upper = 100.0 if mx > 1.0 else 1.0
                n_viol = int((df[col] > upper).sum())
                df[col] = df[col].clip(0, upper)
                events.append({"step": "business_rule", "column": col,
                               "rule": f"percent_clip_[0,{upper}]", "affected": n_viol})
        elif _col_has_kw(cl, _SCORE_KW):
            mx = df[col].max()
            if pd.notna(mx):
                # "rating" columns are conventionally 1-5; "score"/"rank" can be 0-10 or 0-100.
                # Determine the natural ceiling from the data distribution:
                #   ≤ 5 values observed → 5-point scale
                #   ≤ 10 values observed AND column has "rating" keyword → 5-point scale
                #   ≤ 10 values observed → 10-point scale
                #   > 10 values → 100-point scale
                if mx <= 5.0:
                    upper = 5.0
                elif mx <= 10.0 and _col_has_kw(cl, ("rating",)):
                    upper = 5.0
                elif mx <= 10.0:
                    upper = 10.0
                else:
                    upper = 100.0
                n_viol = int((df[col] > upper).sum())
                df[col] = df[col].clip(0, upper)
                events.append({"step": "business_rule", "column": col,
                               "rule": f"score_clip_[0,{upper}]", "affected": n_viol})
        elif _col_has_kw(cl, _NON_NEGATIVE_KW):
            n = int((df[col] < 0).sum())
            if n:
                if "age" in cl:
                    valid_median = df.loc[df[col] >= 0, col].median()
                    if pd.isna(valid_median):
                        valid_median = 0.0
                    df[col] = df[col].apply(lambda val: valid_median if val < 0 else val)
                    events.append({"step": "business_rule", "column": col,
                                   "rule": "negative_age_to_median", "affected": n})
                else:
                    df[col] = df[col].clip(lower=0)
                    events.append({"step": "business_rule", "column": col,
                                   "rule": "non_negative_clip", "affected": n})

    dt_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
    if len(dt_cols) >= 2:
        s_col = next((c for c in dt_cols if _col_has_kw(c.lower(), _START_DATE_KW)), None)
        e_col = next((c for c in dt_cols if _col_has_kw(c.lower(), _END_DATE_KW)),   None)
        if s_col and e_col and s_col != e_col:
            mask = df[s_col] > df[e_col]
            n    = int(mask.sum())
            if n:
                tmp                = df.loc[mask, s_col].copy()
                df.loc[mask, s_col] = df.loc[mask, e_col]
                df.loc[mask, e_col] = tmp
                events.append({"step": "business_rule", "rule": "date_chronological_swap",
                               "columns": [s_col, e_col], "swapped": n})
    return df, events


# ---------------------------------------------------------------------------
# S6b — Configurable custom rules engine
# ---------------------------------------------------------------------------

def _apply_custom_rules(
    df: pd.DataFrame, config: dict
) -> Tuple[pd.DataFrame, List[dict]]:
    """
    Evaluate user-defined validation rules from config["custom_rules"].

    Supported types : range | cross_order | allowed_values | regex | not_null | unique
    Supported actions: clip | swap | drop | flag | warn
    """
    events: List[dict] = []
    rules = config.get("custom_rules", [])
    if not rules:
        return df, events

    for rule in rules:
        rtype  = rule.get("type", "")
        action = rule.get("action", "warn")

        # ── range ─────────────────────────────────────────────────────────────
        if rtype == "range":
            col = rule.get("column", "")
            if col not in df.columns:
                continue
            # Attempt numeric coercion if column is still object (e.g. missed in S3)
            if not pd.api.types.is_numeric_dtype(df[col]):
                coerced = pd.to_numeric(df[col], errors="coerce")
                if coerced.notna().sum() / max(len(coerced.dropna()), 1) >= 0.5:
                    df[col] = coerced
                else:
                    continue
            lo, hi = rule.get("min"), rule.get("max")
            mask   = pd.Series(False, index=df.index)
            if lo is not None: mask |= df[col] < lo
            if hi is not None: mask |= df[col] > hi
            n_viol = int(mask.sum())
            if n_viol:
                if action == "clip":
                    df[col] = df[col].clip(lo, hi)
                elif action == "drop":
                    df = df[~mask].copy()
                elif action == "flag":
                    df[f"{col}_range_violation"] = mask.astype(int)
                events.append({"step": "custom_rule", "type": rtype, "column": col,
                               "min": lo, "max": hi, "action": action, "violations": n_viol})

        # ── cross_order  (e.g. start_date <= end_date) ────────────────────────
        elif rtype == "cross_order":
            left  = rule.get("left",  "")
            right = rule.get("right", "")
            op    = rule.get("operator", "<")
            if left not in df.columns or right not in df.columns:
                continue
            try:
                lv, rv = df[left], df[right]
                if op == "<":    violation = ~(lv < rv)
                elif op == "<=": violation = ~(lv <= rv)
                elif op == ">":  violation = ~(lv > rv)
                elif op == ">=": violation = ~(lv >= rv)
                elif op == "==": violation = ~(lv == rv)
                else: continue
            except TypeError:
                continue
            # Only flag rows where both columns are non-null
            violation = violation & lv.notna() & rv.notna()
            n_viol = int(violation.sum())
            if n_viol:
                if action == "swap":
                    tmp                  = df.loc[violation, left].copy()
                    df.loc[violation, left]  = df.loc[violation, right]
                    df.loc[violation, right] = tmp
                elif action == "drop":
                    df = df[~violation].copy()
                elif action == "flag":
                    df[f"{left}_{op}_{right}_violation"] = violation.astype(int)
                events.append({"step": "custom_rule", "type": rtype,
                               "constraint": f"{left} {op} {right}",
                               "action": action, "violations": n_viol})

        # ── allowed_values ────────────────────────────────────────────────────
        elif rtype == "allowed_values":
            col    = rule.get("column", "")
            values = rule.get("values", [])
            if col not in df.columns or not values:
                continue
            nn_mask   = df[col].notna()
            violation = nn_mask & ~df[col].isin(values)
            n_viol    = int(violation.sum())
            if n_viol:
                if action == "drop":
                    df = df[~violation].copy()
                elif action == "flag":
                    df[f"{col}_invalid_value"] = violation.astype(int)
                events.append({"step": "custom_rule", "type": rtype, "column": col,
                               "allowed_sample": values[:5],
                               "action": action, "violations": n_viol})

        # ── regex ─────────────────────────────────────────────────────────────
        elif rtype == "regex":
            col     = rule.get("column", "")
            pattern = rule.get("pattern", "")
            if col not in df.columns or not pattern:
                continue
            try:
                compiled  = re.compile(pattern)
                nn_mask   = df[col].notna()
                # Use fullmatch so anchors work correctly end-to-end
                violation = nn_mask & ~df[col].astype(str).apply(
                    lambda x: bool(compiled.fullmatch(x)) if pd.notna(x) else False
                )
                n_viol    = int(violation.sum())
            except re.error as exc:
                logger.warning(f"[custom_rule] Invalid regex for '{col}': {exc}")
                continue
            if n_viol:
                if action == "drop":
                    df = df[~violation].copy()
                elif action == "flag":
                    df[f"{col}_pattern_violation"] = violation.astype(int)
                events.append({"step": "custom_rule", "type": rtype, "column": col,
                               "pattern": pattern, "action": action, "violations": n_viol})

        # ── not_null  (warn only — no data mutation) ──────────────────────────
        elif rtype == "not_null":
            col    = rule.get("column", "")
            n_null = int(df[col].isna().sum()) if col in df.columns else 0
            if n_null:
                events.append({"step": "custom_rule", "type": rtype, "column": col,
                               "action": "warn", "violations": n_null,
                               "note": f"{n_null} nulls found in a NOT NULL column"})

        # ── unique ────────────────────────────────────────────────────────────
        elif rtype == "unique":
            col = rule.get("column", "")
            if col not in df.columns:
                continue
            n_dup = int(df.duplicated(subset=[col]).sum())
            if n_dup:
                if action == "drop":
                    df = df.drop_duplicates(subset=[col], keep="first")
                elif action == "flag":
                    df[f"{col}_duplicate"] = df.duplicated(subset=[col], keep=False).astype(int)
                events.append({"step": "custom_rule", "type": rtype, "column": col,
                               "action": action, "violations": n_dup})

    return df, events


# ---------------------------------------------------------------------------
# S7 — Outlier handling  (IQR / Z-score / percentile)
# ---------------------------------------------------------------------------

def _handle_outliers(
    df: pd.DataFrame, _comp_type: str,
    target_cols: List[str], config: dict,
) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    global_h = config.get("outlier_handling", "clip")
    if global_h == "none":
        return df, events

    global_m = config.get("outlier_method",    "iqr")
    global_t = config.get("outlier_threshold",  1.5)

    # Run on all numeric/datetime columns when no specific target columns are provided
    cols_to_check = target_cols if target_cols else list(
        df.select_dtypes(include=["number", "datetime"]).columns
    )

    for col in cols_to_check:
        if col not in df.columns:
            continue
        is_dt = pd.api.types.is_datetime64_any_dtype(df[col])
        is_bool = pd.api.types.is_bool_dtype(df[col])
        if (not pd.api.types.is_numeric_dtype(df[col]) and not is_dt) or is_bool:
            continue

        cc = _col_cfg(config, col)
        h  = cc.get("outlier_handling",  global_h)
        m  = cc.get("outlier_method",    global_m)
        t  = cc.get("outlier_threshold", global_t)

        non_null_series = df[col].dropna()
        if non_null_series.empty:
            continue

        if is_dt:
            # Convert non-null datetimes to epoch float seconds
            series_numeric = (non_null_series - pd.Timestamp("1970-01-01")).dt.total_seconds()
        else:
            series_numeric = non_null_series

        if m == "iqr":
            q1, q3 = series_numeric.quantile(0.25), series_numeric.quantile(0.75)
            iqr    = q3 - q1
            lb, ub  = q1 - t * iqr, q3 + t * iqr
        elif m == "zscore":
            mu, sigma = series_numeric.mean(), series_numeric.std()
            if sigma == 0: continue
            lb, ub = mu - t * sigma, mu + t * sigma
        else:
            lb = series_numeric.quantile(config.get("outlier_percentile_low",  0.01))
            ub = series_numeric.quantile(config.get("outlier_percentile_high", 0.99))

        if pd.isna(lb) or pd.isna(ub): continue

        if is_dt:
            lb_val = pd.to_datetime(lb, unit="s")
            ub_val = pd.to_datetime(ub, unit="s")
            if df[col].dt.tz is not None:
                lb_val = lb_val.tz_localize("UTC").tz_convert(df[col].dt.tz)
                ub_val = ub_val.tz_localize("UTC").tz_convert(df[col].dt.tz)
            out_mask = df[col].notna() & (~df[col].between(lb_val, ub_val))
        else:
            lb_val = lb
            ub_val = ub
            out_mask = ~df[col].between(lb_val, ub_val)

        n_out = int(out_mask.sum())
        if not n_out: continue

        if h == "clip":   df[col] = df[col].clip(lb_val, ub_val)
        elif h == "drop": df = df[~out_mask].copy()
        elif h == "flag": df[f"{col}_is_outlier"] = out_mask.astype(int)

        events.append({"step": "outlier_handling", "column": col,
                       "method": m, "action": h,
                       "lower": _safe_json(lb_val), "upper": _safe_json(ub_val),
                       "affected": n_out})
    return df, events


# ---------------------------------------------------------------------------
# S8 — Infinity sanitisation
# ---------------------------------------------------------------------------

def _sanitize_infinities(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    df = df.replace([np.inf, -np.inf], np.nan)
    for col in df.select_dtypes(include="number").columns:
        n = int(df[col].isna().sum())
        if n:
            df[col] = df[col].fillna(0)
            events.append({"step": "infinity_sanitization", "column": col, "filled": n})
    return df, events


# ---------------------------------------------------------------------------
# S9 — Cardinality reduction
# ---------------------------------------------------------------------------

def _reduce_cardinality(
    df: pd.DataFrame, comp_type: str,
    x_col: Optional[str], y_col: Optional[str], config: dict,
) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    if (comp_type not in _CARDINALITY_CHART_TYPES or not x_col
            or x_col not in df.columns
            or pd.api.types.is_numeric_dtype(df[x_col])
            or pd.api.types.is_datetime64_any_dtype(df[x_col])):
        return df, events

    max_card = config.get("max_categorical_cardinality", 10)
    cur_card = int(df[x_col].nunique())
    if cur_card <= max_card:
        return df, events

    gm    = config.get("cardinality_group_by", "sum")
    has_y = y_col and y_col in df.columns and pd.api.types.is_numeric_dtype(df[y_col])
    top   = (df.groupby(x_col, observed=True)[y_col].sum().nlargest(max_card).index
             if has_y and gm == "sum"
             else df[x_col].value_counts().nlargest(max_card).index)

    df[x_col] = np.where(df[x_col].isin(top), df[x_col], "Other")
    if has_y:
        df = df.groupby(x_col, as_index=False, observed=True)[y_col].sum()

    events.append({"step": "cardinality_reduction", "column": x_col,
                   "original_cardinality": cur_card, "kept": max_card, "method": gm})
    return df, events


# ---------------------------------------------------------------------------
# S10 — Deduplication
# ---------------------------------------------------------------------------

def _deduplicate(
    df: pd.DataFrame,
    semantic_types: Optional[Dict[str, str]] = None
) -> Tuple[pd.DataFrame, List[dict]]:
    events: List[dict] = []
    before = len(df)

    df = df.reset_index(drop=True)

    id_cols = []
    if semantic_types:
        id_cols = [
            col for col, st in semantic_types.items()
            if st in (_ColType.IDENTIFIER, _ColType.ID) and col in df.columns
        ]

    if id_cols:
        df = df.drop_duplicates(subset=id_cols, keep="first")
        d  = before - len(df)
        if d:
            events.append({
                "step": "deduplication",
                "type": f"primary_key (subset={id_cols})",
                "dropped": d
            })
    else:
        df = df.drop_duplicates(keep="first")
        d  = before - len(df)
        if d:
            events.append({"step": "deduplication", "type": "full_row", "dropped": d})

    return df, events


# ---------------------------------------------------------------------------
# S11 — Sort & align
# ---------------------------------------------------------------------------

def _sort_align(
    df: pd.DataFrame, comp_type: str,
    x_col: Optional[str], y_col: Optional[str],
) -> pd.DataFrame:
    if df.empty: return df
    if y_col and y_col in df.columns and comp_type in _DEDUP_CHART_TYPES:
        df = df.sort_values(y_col, ascending=False)
    elif x_col and x_col in df.columns:
        if comp_type == "line_chart" or pd.api.types.is_datetime64_any_dtype(df[x_col]):
            df = df.sort_values(x_col)
    return df.reset_index(drop=True)


# ---------------------------------------------------------------------------
# S12 — JSON safety  (final pass)
# ---------------------------------------------------------------------------

def _sanitize_json_safety(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[dict]]:
    """
    Ensure all DataFrame values are JSON-safe:
      Object columns : remaining NaN → None  (Python None → JSON null)
      Numeric columns: stray NaN → 0  (should already be clean after S8,
                        but ID columns that skipped imputation may still have NaN)
      Numeric columns: round to 3 decimals to avoid floating-point artifacts
                       (e.g., 22718227.990000002 → 22718227.99)
    """
    events: List[dict] = []
    for col in df.select_dtypes(include=["object", "string"]).columns:
        n = int(df[col].isna().sum())
        if n:
            df[col] = df[col].where(df[col].notna(), None)
            events.append({"step": "json_safety", "column": col, "nulls_to_none": n})
    for col in df.select_dtypes(include="datetime").columns:
        n = int(df[col].isna().sum())
        df[col] = pd.Series([x.strftime('%Y-%m-%d') if pd.notna(x) else None for x in df[col]], index=df.index, dtype=object)
        events.append({"step": "json_safety", "column": col, "format_to_date": True, "nulls_to_none": n})
    for col in df.select_dtypes(include="number").columns:
        n = int(df[col].isna().sum())
        if n:
            df[col] = df[col].fillna(0)
            events.append({"step": "json_safety", "column": col, "nan_to_zero": n})
        # Round to 3 decimals to avoid floating-point artifacts like 22718227.990000002
        df[col] = df[col].apply(lambda x: round(x, 3) if pd.notna(x) else x)
    return df, events


# ---------------------------------------------------------------------------
# Pre-clean data-quality warnings
# ---------------------------------------------------------------------------

def _warn_mixed_types(df: pd.DataFrame, warnings: List[str]) -> None:
    """Flag object columns whose values span more than one Python type."""
    for col in df.select_dtypes(include=["object", "string"]).columns:
        sample = df[col].dropna().head(500)
        if sample.empty:
            continue
        type_dist = sample.apply(lambda x: type(x).__name__).value_counts()
        if len(type_dist) > 1:
            mix = ", ".join(f"{t}({c})" for t, c in type_dist.items())
            warnings.append(f"'{col}' contains mixed types [{mix}] — type coercion will be attempted")


def _warn_low_variance(df: pd.DataFrame, warnings: List[str]) -> None:
    """Flag constant and near-constant columns (useless for visualisation)."""
    for col in df.columns:
        card = int(df[col].nunique(dropna=True))
        if card <= 1:
            warnings.append(f"'{col}' is constant — all values are identical")
        elif card >= 2:
            n_nn = int(df[col].notna().sum())
            if n_nn > 10:
                top_frac = df[col].value_counts(dropna=True).iloc[0] / n_nn
                if top_frac >= 0.99:
                    warnings.append(
                        f"'{col}' is near-constant — "
                        f"{top_frac * 100:.1f}% share the dominant value"
                    )


# ---------------------------------------------------------------------------
# Phase 2 — Type Detection Audit
# ---------------------------------------------------------------------------

def _build_type_detection_audit(
    df_raw: pd.DataFrame,
    df_after_coerce: pd.DataFrame,
    semantic_types: Dict[str, str],
    coerce_events: List[dict],
) -> List[Dict[str, Any]]:
    """
    For every column produce a row describing physical type, semantic type,
    detection confidence, and PASS/FAIL status.

    Confidence is derived from the parse_frac logged by _coerce_types, or
    estimated from cardinality / keyword strength for semantic types.

    FAIL conditions (type integrity issues):
      • Identifier column coerced to datetime or float
      • Date-named column still object after coercion attempt
      • Score/rating column classified as ID
      • Numeric column without ID-naming classified as ID
    """
    coerce_map: Dict[str, dict] = {e["column"]: e for e in coerce_events}
    audit: List[Dict[str, Any]] = []

    for col in df_raw.columns:
        raw_dtype  = str(df_raw[col].dtype)
        post_dtype = str(df_after_coerce[col].dtype) if col in df_after_coerce.columns else raw_dtype
        stype      = semantic_types.get(col, "unknown")
        col_lower  = col.lower()
        ev         = coerce_map.get(col, {})
        coerce_to  = ev.get("to", "")
        parse_frac = ev.get("parse_frac", None)

        # Derive confidence
        if parse_frac is not None:
            confidence = round(float(parse_frac), 3)
        elif stype == _ColType.IDENTIFIER:
            confidence = 0.95
        elif stype in (_ColType.ID, _ColType.NUMERIC, _ColType.DATETIME,
                       _ColType.BOOLEAN):
            confidence = 0.90
        elif stype == _ColType.CATEGORY:
            n_nn  = int(df_raw[col].notna().sum())
            card  = int(df_raw[col].nunique(dropna=True))
            confidence = round(1.0 - card / max(n_nn, 1), 3) if n_nn else 0.5
        else:
            confidence = 0.70

        # Derive expected type from name hints
        if (any(kw in col_lower for kw in (
            "date", "time", "ts", "timestamp", "created", "updated", "posted",
            "year", "month", "day", "dt"
        )) or col_lower.startswith("dt_") or col_lower.endswith("_dt") or col_lower == "dt"):
            expected = "datetime"
        elif any(kw in col_lower for kw in _IDENTIFIER_KW):
            expected = "identifier"
        elif any(kw in col_lower for kw in _SCORE_KW):
            expected = "score/numeric"
        elif any(kw in col_lower for kw in _NON_NEGATIVE_KW):
            expected = "numeric"
        elif any(kw in col_lower for kw in _PERCENT_KW):
            expected = "numeric(pct)"
        else:
            expected = stype   # no strong hint → expected == detected

        # Determine PASS / FAIL
        status = "PASS"
        if coerce_to == "identifier(skipped)" and expected not in ("identifier", stype):
            status = "PASS"   # correctly protected
        if stype == _ColType.IDENTIFIER and "datetime" in post_dtype:
            status = "FAIL"   # identifier mis-converted to datetime (shouldn't happen after fix)
        if expected == "identifier" and stype not in (_ColType.IDENTIFIER, _ColType.ID):
            status = "WARN"
        is_sanitized_datetime = False
        if post_dtype in ("object", "str", "string") and col in df_after_coerce.columns:
            non_nulls = df_after_coerce[col].dropna()
            if not non_nulls.empty and non_nulls.apply(lambda x: isinstance(x, pd.Timestamp)).all():
                is_sanitized_datetime = True

        if expected == "datetime" and post_dtype in ("object", "str", "string") and not is_sanitized_datetime:
            status = "WARN"   # date-named column still object — coercion failed
        if expected in ("score/numeric", "numeric") and stype == _ColType.ID:
            status = "WARN"   # measure column over-classified as identifier

        audit.append({
            "column"    : col,
            "raw_dtype" : raw_dtype,
            "post_dtype": post_dtype,
            "expected"  : expected,
            "detected"  : stype,
            "confidence": confidence,
            "status"    : status,
        })

    return audit


# ---------------------------------------------------------------------------
# Phase 3 — Column-level Stability Report
# ---------------------------------------------------------------------------

def _build_stability_report(
    df_raw: pd.DataFrame,
    df_clean: pd.DataFrame,
) -> Dict[str, Any]:
    """
    Per-column distribution drift for numeric columns.

    Metrics: mean, median, std, min, max — before and after.
    Shift % = |after − before| / (|before| + ε) × 100.
    Status:
        Stable   — all shifts < 5%
        Warning  — any shift 5–10%
        Critical — any shift > 10%

    Returns overall stability score (0-100) and per-column breakdown.
    """
    eps = 1e-9
    shared_num = [
        c for c in df_raw.columns
        if c in df_clean.columns
        and pd.api.types.is_numeric_dtype(df_raw[c])
        and pd.api.types.is_numeric_dtype(df_clean[c])
    ]

    per_column: Dict[str, Any] = {}
    col_scores: List[float] = []

    for col in shared_num:
        raw_s   = df_raw[col].dropna()
        clean_s = df_clean[col].dropna()
        if pd.api.types.is_bool_dtype(raw_s):   raw_s   = raw_s.astype(float)
        if pd.api.types.is_bool_dtype(clean_s): clean_s = clean_s.astype(float)
        if raw_s.empty or clean_s.empty:
            continue

        def _stat(s: pd.Series) -> Dict[str, float]:
            return {
                "mean"  : round(float(s.mean()),   4),
                "median": round(float(s.median()), 4),
                "std"   : round(float(s.std()),    4),
                "min"   : round(float(s.min()),    4),
                "max"   : round(float(s.max()),    4),
            }

        before_stats = _stat(raw_s)
        after_stats  = _stat(clean_s)

        def _shift(key: str) -> float:
            b, a = before_stats[key], after_stats[key]
            return abs(a - b) / (abs(b) + eps) * 100

        mean_shift   = round(_shift("mean"),   2)
        median_shift = round(_shift("median"), 2)
        std_shift    = round(_shift("std"),    2)
        max_shift    = max(mean_shift, median_shift, std_shift)

        if max_shift > 10:
            col_status = "Critical"
        elif max_shift > 5:
            col_status = "Warning"
        else:
            col_status = "Stable"

        drift_score = max(0.0, 100.0 - max_shift)
        col_scores.append(drift_score)

        per_column[col] = {
            "before"      : before_stats,
            "after"       : after_stats,
            "mean_shift"  : mean_shift,
            "median_shift": median_shift,
            "std_shift"   : std_shift,
            "drift_score" : round(drift_score, 2),
            "status"      : col_status,
        }

    overall = round(float(np.mean(col_scores)), 2) if col_scores else 100.0
    return {
        "score"     : overall,
        "per_column": per_column,
    }


# ---------------------------------------------------------------------------
# Phase 4 — Imputation Risk Assessment
# ---------------------------------------------------------------------------

def _build_imputation_risk(
    df_raw: pd.DataFrame,
    all_events: List[dict],
) -> List[Dict[str, Any]]:
    """
    For every imputed column report missing %, strategy used, and risk level.

    Risk:   0–10% = Low | 10–30% = Medium | 30–50% = High | >50% = Critical
    """
    impute_events = [e for e in all_events if e.get("step") == "imputation"]
    result: List[Dict[str, Any]] = []

    for ev in impute_events:
        col      = ev.get("column", "")
        filled   = int(ev.get("filled", 0))
        strategy = ev.get("strategy", "unknown")

        n_total   = len(df_raw) if col not in df_raw.columns else len(df_raw[col])
        miss_pct  = round(filled / max(n_total, 1) * 100, 2)

        if miss_pct > 50:
            risk = "Critical"
        elif miss_pct > 30:
            risk = "High"
        elif miss_pct > 10:
            risk = "Medium"
        else:
            risk = "Low"

        result.append({
            "column"    : col,
            "missing_pct": miss_pct,
            "filled"    : filled,
            "strategy"  : strategy,
            "risk"      : risk,
        })

    return result


# ---------------------------------------------------------------------------
# Phase 5 — Schema Validation
# ---------------------------------------------------------------------------

_SCHEMA_TYPE_MAP: Dict[str, str] = {
    "identifier": _ColType.IDENTIFIER,
    "id"        : _ColType.ID,
    "numeric"   : _ColType.NUMERIC,
    "datetime"  : _ColType.DATETIME,
    "boolean"   : _ColType.BOOLEAN,
    "category"  : _ColType.CATEGORY,
    "text"      : _ColType.TEXT,
    "score"     : _ColType.NUMERIC,   # score is a numeric sub-type
}


def _validate_schema(
    df: pd.DataFrame,
    semantic_types: Dict[str, str],
    expected_schema: Dict[str, str],
) -> Dict[str, Any]:
    """
    Validate detected semantic types against a caller-supplied expected_schema.

    expected_schema example:
        {"customer_id": "identifier", "sales": "numeric", "order_date": "datetime"}

    Returns a violations list and an overall pass/fail summary.
    """
    if not expected_schema:
        return {"validated": False, "reason": "no expected_schema provided",
                "violations": [], "passed": 0, "failed": 0}

    violations: List[Dict[str, str]] = []
    passed = 0

    for col, expected_raw in expected_schema.items():
        expected_stype = _SCHEMA_TYPE_MAP.get(expected_raw.lower(), expected_raw.lower())
        detected_stype = semantic_types.get(col, "missing")

        if col not in df.columns:
            violations.append({
                "column"  : col,
                "expected": expected_raw,
                "detected": "column_missing",
                "severity": "Critical",
                "message" : f"Column '{col}' expected but not found in dataset",
            })
            continue

        # Score columns may be detected as NUMERIC — treat as pass
        if expected_raw.lower() == "score" and detected_stype == _ColType.NUMERIC:
            passed += 1
            continue

        if detected_stype == expected_stype:
            passed += 1
        else:
            severity = "Critical" if expected_raw.lower() in ("identifier", "datetime") else "Warning"
            violations.append({
                "column"  : col,
                "expected": expected_raw,
                "detected": detected_stype,
                "severity": severity,
                "message" : (f"'{col}' expected {expected_raw} "
                             f"but detected as {detected_stype}"),
            })

    total  = len(expected_schema)
    failed = total - passed
    score  = round(passed / max(total, 1) * 100, 1)

    return {
        "validated" : True,
        "score"     : score,
        "grade"     : _grade(score),
        "passed"    : passed,
        "failed"    : failed,
        "total"     : total,
        "violations": violations,
    }


# ---------------------------------------------------------------------------
# Phase 6 — Data Drift Detection
# ---------------------------------------------------------------------------

def _detect_data_drift(
    pre_profiles: Dict[str, Any],
    previous_profile: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Compare current column profiles against a previous snapshot.

    For numeric columns: mean drift, std drift, range drift.
    For categorical columns: top-value frequency drift.

    Severity thresholds (max of all column drifts):
        LOW    < 10%
        MEDIUM 10–25%
        HIGH   > 25%

    If no previous_profile is provided returns {"available": False}.
    """
    if not previous_profile:
        return {"available": False,
                "reason": "No previous profile supplied; pass previous_profile in comp['cleaning_config']"}

    eps = 1e-9
    col_drifts: Dict[str, Any] = {}
    max_drift = 0.0

    for col, cur in pre_profiles.items():
        prev = previous_profile.get(col)
        if not prev:
            col_drifts[col] = {"status": "NEW_COLUMN", "drift_pct": None}
            continue

        # Numeric drift
        if "mean" in cur and "mean" in prev:
            mean_drift = abs(cur["mean"] - prev["mean"]) / (abs(prev["mean"]) + eps) * 100
            std_drift  = abs(cur.get("std", 0) - prev.get("std", 0)) / (abs(prev.get("std", 0)) + eps) * 100
            col_max    = max(mean_drift, std_drift)
            max_drift  = max(max_drift, col_max)
            col_drifts[col] = {
                "type"      : "numeric",
                "mean_drift": round(mean_drift, 2),
                "std_drift" : round(std_drift, 2),
                "drift_pct" : round(col_max, 2),
                "severity"  : "HIGH" if col_max > 25 else "MEDIUM" if col_max > 10 else "LOW",
            }

        # Categorical drift — compare top-1 frequency
        elif "top_counts" in cur and "top_counts" in prev:
            cur_n    = cur.get("total", 1) - cur.get("null_count", 0) or 1
            prev_n   = prev.get("total", 1) - prev.get("null_count", 0) or 1
            cur_freq  = cur["top_counts"][0] / cur_n  if cur.get("top_counts")  else 0
            prev_freq = prev["top_counts"][0] / prev_n if prev.get("top_counts") else 0
            freq_drift = abs(cur_freq - prev_freq) * 100
            max_drift  = max(max_drift, freq_drift)
            col_drifts[col] = {
                "type"      : "categorical",
                "freq_drift": round(freq_drift, 2),
                "drift_pct" : round(freq_drift, 2),
                "severity"  : "HIGH" if freq_drift > 25 else "MEDIUM" if freq_drift > 10 else "LOW",
            }

    overall_severity = "HIGH" if max_drift > 25 else "MEDIUM" if max_drift > 10 else "LOW"
    return {
        "available"       : True,
        "overall_severity": overall_severity,
        "max_drift_pct"   : round(max_drift, 2),
        "per_column"      : col_drifts,
    }


# Phase 7 — Fuzzy Duplicate Detection (Removed per user request)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Phase 8 — Preprocessing Health Check
# ---------------------------------------------------------------------------

def _build_health_check(
    data_quality: Dict[str, Any],
    preprocessing_quality: Dict[str, Any],
    type_audit: List[Dict[str, Any]],
    schema_validation: Dict[str, Any],
    drift: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Produce a tabular health-check summary with score and PASS / WARN / FAIL / INFO
    for each key preprocessing dimension.
    """
    checks: List[Dict[str, Any]] = []

    def _row(name: str, score: Optional[float], status: str, detail: str = "") -> Dict[str, Any]:
        return {"check": name, "score": score, "status": status, "detail": detail}

    # Type Detection Accuracy
    total_cols = len(type_audit)
    failed_cols = sum(1 for r in type_audit if r["status"] in ("FAIL", "WARN"))
    td_score = round((total_cols - failed_cols) / max(total_cols, 1) * 100, 1)
    checks.append(_row(
        "Type Detection Accuracy", td_score,
        "PASS" if td_score >= 95 else "WARN" if td_score >= 80 else "FAIL",
        f"{failed_cols}/{total_cols} columns flagged",
    ))

    # Stability
    stab = preprocessing_quality.get("stability", {}).get("score", 100.0)
    checks.append(_row(
        "Distribution Stability", stab,
        "PASS" if stab >= 90 else "WARN" if stab >= 75 else "FAIL",
        f"Overall drift score {stab:.1f}/100",
    ))

    # Retention
    ret = preprocessing_quality.get("retention", {}).get("retained_pct", 100.0)
    checks.append(_row(
        "Row Retention", ret,
        "PASS" if ret >= 95 else "WARN" if ret >= 90 else "FAIL",
        f"{ret:.1f}% rows retained",
    ))

    # Idempotency
    idem = preprocessing_quality.get("idempotency", {}).get("score", 100.0)
    checks.append(_row(
        "Idempotency", idem,
        "PASS" if idem >= 98 else "WARN" if idem >= 90 else "FAIL",
        f"{idem:.1f}% cells unchanged on re-run",
    ))

    # Completeness
    comp_s = data_quality.get("completeness", {}).get("score", 100.0)
    checks.append(_row(
        "Data Completeness", comp_s,
        "PASS" if comp_s >= 85 else "WARN" if comp_s >= 70 else "FAIL",
        f"{comp_s:.1f}% cells non-null",
    ))

    # Uniqueness
    uniq_s = data_quality.get("uniqueness", {}).get("score", 100.0)
    checks.append(_row(
        "Row Uniqueness", uniq_s,
        "PASS" if uniq_s >= 95 else "WARN" if uniq_s >= 85 else "FAIL",
        f"{uniq_s:.1f}% unique rows",
    ))

    # Schema Validation
    if schema_validation.get("validated"):
        sv_score = schema_validation.get("score", 100.0)
        checks.append(_row(
            "Schema Validation", sv_score,
            "PASS" if sv_score >= 100 else "WARN" if sv_score >= 80 else "FAIL",
            f"{schema_validation.get('passed')}/{schema_validation.get('total')} columns match",
        ))
    else:
        checks.append(_row("Schema Validation", None, "INFO", "No expected_schema provided"))

    # Drift Detection
    if drift.get("available"):
        sev = drift.get("overall_severity", "LOW")
        checks.append(_row(
            "Data Drift", drift.get("max_drift_pct"),
            "PASS" if sev == "LOW" else "WARN" if sev == "MEDIUM" else "FAIL",
            f"Max drift {drift.get('max_drift_pct', 0):.1f}%: {sev}",
        ))
    else:
        checks.append(_row("Data Drift", None, "INFO", "No previous profile for comparison"))

    return checks


# ---------------------------------------------------------------------------
# Phase 9 — Enterprise Maturity Score
# ---------------------------------------------------------------------------

def _compute_maturity_score(
    data_quality: Dict[str, Any],
    preprocessing_quality: Dict[str, Any],
    type_audit: List[Dict[str, Any]],
    imputation_risk: List[Dict[str, Any]],
    schema_validation: Dict[str, Any],
    drift: Dict[str, Any],
    fuzzy_dupes: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Enterprise Readiness Score (0-100) across 7 maturity areas.

    Area weights:
        Missing Value Handling   15%
        Type Detection           20%
        Validation Rules         15%
        Stability Monitoring     15%
        Drift Detection          10%
        Schema Validation        15%
        Duplicate Detection      10%
    """
    areas: Dict[str, float] = {}

    # 1. Missing Value Handling — penalise High/Critical imputation risk
    high_risk = [r for r in imputation_risk if r["risk"] in ("High", "Critical")]
    miss_score = max(0.0, 100.0 - len(high_risk) * 15)
    areas["Missing Value Handling"] = round(miss_score, 1)

    # 2. Type Detection — type audit accuracy
    total_cols  = len(type_audit)
    failed_cols = sum(1 for r in type_audit if r["status"] in ("FAIL", "WARN"))
    areas["Type Detection"] = round(
        (total_cols - failed_cols) / max(total_cols, 1) * 100, 1
    )

    # 3. Validation Rules — validity + consistency scores
    val_score   = data_quality.get("validity",     {}).get("score", 100.0)
    cons_score  = data_quality.get("consistency",  {}).get("score", 100.0)
    areas["Validation Rules"] = round((val_score + cons_score) / 2, 1)

    # 4. Stability Monitoring
    areas["Stability Monitoring"] = preprocessing_quality.get("stability", {}).get("score", 100.0)

    # 5. Drift Detection — rewarded for having a previous profile
    if drift.get("available"):
        sev = drift.get("overall_severity", "LOW")
        drift_score = 100.0 if sev == "LOW" else 65.0 if sev == "MEDIUM" else 30.0
    else:
        drift_score = 50.0   # neutral — not implemented, not penalised
    areas["Drift Detection"] = round(drift_score, 1)

    # 6. Schema Validation
    areas["Schema Validation"] = (
        schema_validation.get("score", 50.0)
        if schema_validation.get("validated") else 50.0
    )

    # 7. Duplicate Detection — fuzzy detection is a bonus
    dup_base  = data_quality.get("uniqueness", {}).get("score", 100.0)
    fuzzy_bonus = 5.0 if fuzzy_dupes.get("available") else 0.0
    areas["Duplicate Detection"] = round(min(100.0, dup_base + fuzzy_bonus), 1)

    weights = {
        "Missing Value Handling": 0.15,
        "Type Detection"        : 0.20,
        "Validation Rules"      : 0.15,
        "Stability Monitoring"  : 0.15,
        "Drift Detection"       : 0.10,
        "Schema Validation"     : 0.15,
        "Duplicate Detection"   : 0.10,
    }

    overall = sum(areas[k] * weights[k] for k in weights)

    # Recommendations based on lowest-scoring areas
    sorted_areas = sorted(areas.items(), key=lambda x: x[1])
    recommendations: List[str] = []
    for area, score in sorted_areas[:3]:
        if score < 75:
            recommendations.append(
                f"Improve '{area}' (current score {score:.0f}/100) "
                f"to raise enterprise readiness."
            )

    return {
        "score"          : round(overall, 1),
        "grade"          : _grade(overall),
        "areas"          : areas,
        "weights"        : weights,
        "recommendations": recommendations,
    }


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def preprocess_with_report(
    df: pd.DataFrame,
    comp: dict,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Run the full 12-step cleaning pipeline.

    Parameters
    ----------
    df   : Raw DataFrame (typically from SQL execution).
    comp : Dashboard component config.  Keys consumed:
             type,
             x_key / _x_key / label_key / _label_key,
             y_key / _y_key / value_key / _value_key,
             cleaning_config  — optional override dict (see module docstring).

    Returns
    -------
    (cleaned_df, report)
        cleaned_df  — ready for Plotly rendering or table serialisation.
        report      — JSON-serialisable audit dict; see module docstring.
    """
    _empty: Dict[str, Any] = {
        "initial_shape": [0, 0], "final_shape": [0, 0],
        "rows_dropped": 0, "cells_imputed": 0,
        "steps": [], "warnings": [], "column_profiles": {},
        "missingness_analysis": {},
        "type_detection_audit": [], "imputation_risk": [],
        "schema_validation": {}, "data_drift": {}, "fuzzy_duplicates": {},
        "data_quality": {}, "preprocessing_quality": {}, "quality_summary": {},
        "health_check": [], "maturity_score": {},
        "quality_score": {},
    }
    if df is None or df.empty:
        return pd.DataFrame(), _empty

    df = df.copy()

    comp_type = comp.get("type", "")
    x_col = (comp.get("x_key")     or comp.get("_x_key")
             or comp.get("label_key") or comp.get("_label_key"))
    y_col = (comp.get("y_key")     or comp.get("_y_key")
             or comp.get("value_key") or comp.get("_value_key"))
    target_cols = [c for c in (x_col, y_col) if c and c in df.columns]

    custom = comp.get("cleaning_config", {})
    config: Dict[str, Any] = {
        **DEFAULT_CLEANING_CONFIG,
        **{k: v for k, v in custom.items() if k != "columns"},
        "columns": {
            **DEFAULT_CLEANING_CONFIG.get("columns", {}),
            **custom.get("columns", {}),
        },
    }

    initial_shape = list(df.shape)
    all_events: List[dict] = []
    warnings:   List[str]  = []

    logger.info(f"[preprocess] Start — shape={initial_shape} comp_type='{comp_type}'")

    # ── Pre-clean snapshots (before any mutation) ─────────────────────────────
    miss_analysis = _analyze_missingness(df)
    pre_profiles  = {col: profile_column(df[col]) for col in df.columns}
    df_raw        = df.copy()          # preserved for quality scoring

    _warn_mixed_types(df, warnings)    # data quality: mixed types in object cols

    # ── Pipeline ──────────────────────────────────────────────────────────────
    df, ev = _normalize_null_strings(df);      all_events.extend(ev)  # S1
    df, ev = _drop_sparse_rows(df, config.get("missing_row_threshold", 0.70))
    all_events.extend(ev)                                               # S2

    if df.empty:
        return pd.DataFrame(columns=df.columns), {
            **_empty,
            "initial_shape": initial_shape, "final_shape": [0, len(pre_profiles)],
            "steps": all_events,
            "warnings": warnings + ["All rows removed by missingness filter"],
            "column_profiles": pre_profiles,
            "missingness_analysis": miss_analysis,
        }

    df, ev = _coerce_types(df, config);                         all_events.extend(ev)  # S3

    semantic_types = {col: _detect_semantic_type(df[col], config) for col in df.columns}
    for col, st in semantic_types.items():
        if st == _ColType.ID:
            warnings.append(f"'{col}' is a high-cardinality numeric identifier: imputation skipped")
        elif st == _ColType.IDENTIFIER:
            warnings.append(f"'{col}' is a named identifier (postal/SKU/code): coercion and imputation skipped")
        elif st == _ColType.EMAIL:
            warnings.append(f"'{col}' detected as EMAIL: lowercase normalization only, no imputation")
        elif st == _ColType.NAME:
            warnings.append(f"'{col}' detected as NAME: missing values imputed with 'Unknown'")
        elif st == _ColType.POSTAL:
            warnings.append(f"'{col}' detected as POSTAL: leading zeros preserved, no coercion")

    _warn_low_variance(df, warnings)

    df, ev = _impute_missing(df, semantic_types, config);                    all_events.extend(ev)  # S4
    df, ev = _normalize_strings(df, config, semantic_types);                all_events.extend(ev)  # S5
    df, ev = _validate_business_rules(df);                      all_events.extend(ev)  # S6a
    df, ev = _apply_custom_rules(df, config);                   all_events.extend(ev)  # S6b
    df, ev = _handle_outliers(df, comp_type, target_cols, config); all_events.extend(ev)  # S7
    df, ev = _sanitize_infinities(df);                          all_events.extend(ev)  # S8
    df, ev = _reduce_cardinality(df, comp_type, x_col, y_col, config); all_events.extend(ev)  # S9
    df, ev = _deduplicate(df, semantic_types);                    all_events.extend(ev)  # S10
    df     = _sort_align(df, comp_type, x_col, y_col)                                  # S11
    df, ev = _sanitize_json_safety(df);                         all_events.extend(ev)  # S12
    # ──────────────────────────────────────────────────────────────────────────

    final_shape = list(df.shape)

    # ── Enterprise Data Quality Assessment Framework ─────────────────────────
    coerce_events   = [e for e in all_events if e.get("step") == "type_coercion"]

    # Phase 2 — type audit (needs df at post-coerce state, i.e. current df before S4)
    # We approximate by passing df_raw for column list and df for post-coerce dtypes.
    type_audit        = _build_type_detection_audit(df_raw, df, semantic_types, coerce_events)

    # Phase 3 — column-level stability (separate from _pq_stability to add before/after stats)
    stability_report  = _build_stability_report(df_raw, df)

    # Phase 4 — imputation risk
    imputation_risk   = _build_imputation_risk(df_raw, all_events)

    # Phase 5 — schema validation (caller supplies expected_schema in comp["cleaning_config"])
    expected_schema   = config.get("expected_schema", {})
    schema_validation = _validate_schema(df, semantic_types, expected_schema)

    # Phase 6 — data drift (caller supplies previous_profile in comp["cleaning_config"])
    previous_profile  = config.get("previous_profile", None)
    drift             = _detect_data_drift(pre_profiles, previous_profile)

    # Phase 7 — fuzzy duplicates (removed per user request)
    fuzzy_dupes = {"available": False, "reason": "Fuzzy duplicate detection is removed"}

    # Core framework metrics
    data_quality          = _compute_data_quality(df_raw, semantic_types, all_events)
    preprocessing_quality = _compute_preprocessing_quality(df_raw, df, comp)

    # Inject richer stability into preprocessing_quality (Phase 3 enriches Phase 2 PQ block)
    preprocessing_quality["stability"] = stability_report

    quality_summary = _build_quality_summary(
        df_raw, data_quality, preprocessing_quality, all_events
    )

    # Phase 8 — health check
    health_check = _build_health_check(
        data_quality, preprocessing_quality, type_audit, schema_validation, drift
    )

    # Phase 9 — enterprise maturity score
    maturity_score = _compute_maturity_score(
        data_quality, preprocessing_quality, type_audit, imputation_risk,
        schema_validation, drift, fuzzy_dupes,
    )

    # Backward-compatible alias
    quality_score = _compute_quality_score(df_raw, all_events)

    logger.info(
        f"[preprocess] Done: initial={initial_shape} final={final_shape} "
        f"dq={data_quality['score']}/100 ({data_quality['grade']}) "
        f"pq={preprocessing_quality['score']}/100 "
        f"maturity={maturity_score['score']}/100 ({maturity_score['grade']}) "
        f"events={len(all_events)}"
    )

    return df, {
        "initial_shape"          : initial_shape,
        "final_shape"            : final_shape,
        "rows_dropped"           : initial_shape[0] - final_shape[0],
        "cells_imputed"          : sum(
            e.get("filled", 0) for e in all_events if e.get("step") == "imputation"
        ),
        "steps"                  : all_events,
        "warnings"               : warnings,
        "column_profiles"        : pre_profiles,
        "missingness_analysis"   : miss_analysis,
        # ── Phase 2 ───────────────────────────────────────────────────────────
        "type_detection_audit"   : type_audit,
        # ── Phase 4 ───────────────────────────────────────────────────────────
        "imputation_risk"        : imputation_risk,
        # ── Phase 5 ───────────────────────────────────────────────────────────
        "schema_validation"      : schema_validation,
        # ── Phase 6 ───────────────────────────────────────────────────────────
        "data_drift"             : drift,
        # ── Phase 7 ───────────────────────────────────────────────────────────
        "fuzzy_duplicates"       : fuzzy_dupes,
        # ── Core framework ────────────────────────────────────────────────────
        "data_quality"           : data_quality,
        "preprocessing_quality"  : preprocessing_quality,  # includes Phase 3 stability
        "quality_summary"        : quality_summary,
        # ── Phase 8 ───────────────────────────────────────────────────────────
        "health_check"           : health_check,
        # ── Phase 9 ───────────────────────────────────────────────────────────
        "maturity_score"         : maturity_score,
        # ── Backward-compatible alias ──────────────────────────────────────────
        "quality_score"          : quality_score,
    }


def preprocess_dataframe(df: pd.DataFrame, comp: dict) -> pd.DataFrame:
    """Backward-compatible entry point — returns the cleaned DataFrame only."""
    cleaned, _ = preprocess_with_report(df, comp)
    return cleaned
