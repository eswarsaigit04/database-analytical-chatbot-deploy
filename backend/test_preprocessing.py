# test_preprocessing.py
#
# Run from backend/ directory:
#   python test_preprocessing.py
#
# Processes every CSV / Excel file in SOURCE_FOLDER and prints:
#   - Before / After count metrics  (rows, nulls, duplicates, column types, memory)
#   - Before / After data quality   (score, grade, 5 sub-scores)
#   - Before / After preprocessing quality (score, grade, retention, stability …)
#   - Quality summary               (critical issues, warnings, recommendations)
#   - Detailed cleaning steps + column profiles
#   - Saves <name>_processed.csv alongside each source file

from pathlib import Path
import pandas as pd

from services.preprocessor import preprocess_with_report


# ==========================================================
# CONFIG
# ==========================================================

SOURCE_FOLDER = Path(
    r"C:\Users\info\Codes\AI\Database_Analytics\Database_Analytics_V1\backend\db_dumps\ds10"
)

COMP = {
    "type" : "bar_chart",   # bar_chart | line_chart | scatter_chart | histogram | donut_chart | data_table
    "x_key": None,
    "y_key": None,
    # "cleaning_config": {
    #     "outlier_method": "zscore",
    #     "outlier_threshold": 3.0,
    #     "columns": {
    #         "price": {"numeric_impute_strategy": "zero"},
    #     }
    # },
}


# ==========================================================
# RAW METRICS COLLECTOR
# ==========================================================

def collect_metrics(df: pd.DataFrame) -> dict:
    return {
        "rows"            : len(df),
        "columns"         : len(df.columns),
        "missing_cells"   : int(df.isna().sum().sum()),
        "duplicate_rows"  : int(df.duplicated().sum()),
        "numeric_columns" : len(df.select_dtypes(include="number").columns),
        "string_columns"  : len(df.select_dtypes(include="object").columns),
        "datetime_columns": int(sum(
            pd.api.types.is_datetime64_any_dtype(df[c]) for c in df.columns
        )),
        "memory_mb"       : round(df.memory_usage(deep=True).sum() / 1_048_576, 3),
    }


# ==========================================================
# DISPLAY HELPERS
# ==========================================================

W = 110   # total line width

def _line(char: str = "", width: int = 0) -> str:
    return ""

def _header(title: str) -> None:
    print(f"\n# {title}")

def _section(title: str) -> None:
    print(f"\n## {title}")


# ----------------------------------------------------------
# 1. COUNT METRICS  (Before vs After)
# ----------------------------------------------------------

def _print_count_comparison(before: dict, after: dict) -> None:
    _header("DATA COUNT METRICS: Before vs After")

    lw = 24   # label width
    vw = 12   # value column width

    # header row
    print(f"\n  {'Metric':<{lw}}  {'Before':>{vw}}  {'After':>{vw}}  {'Change':>{vw}}  {'Change %':>{vw}}")

    for key, label in [
        ("rows",             "Rows"),
        ("columns",          "Columns"),
        ("missing_cells",    "Missing Cells"),
        ("duplicate_rows",   "Duplicate Rows"),
        ("numeric_columns",  "Numeric Columns"),
        ("string_columns",   "String Columns"),
        ("datetime_columns", "Datetime Columns"),
        ("memory_mb",        "Memory (MB)"),
    ]:
        b = before[key]
        a = after[key]
        if isinstance(b, float):
            delta     = a - b
            delta_str = f"{delta:+.3f}"
            pct_str   = f"{delta / b * 100:+.1f}%" if b else "N/A"
            b_str, a_str = f"{b:.3f}", f"{a:.3f}"
        else:
            delta     = a - b
            delta_str = f"{delta:+d}"
            pct_str   = f"{delta / b * 100:+.1f}%" if b else "N/A"
            b_str, a_str = str(b), str(a)

        # Highlight improvements in missing/dup reduction
        marker = ""
        if key in ("missing_cells", "duplicate_rows") and delta < 0:
            marker = " (improved)"
        elif key in ("missing_cells", "duplicate_rows") and delta > 0:
            marker = " (warning)"

        print(f"  {label:<{lw}}  {b_str:>{vw}}  {a_str:>{vw}}  "
              f"{delta_str:>{vw}}  {pct_str:>{vw}}{marker}")


# ----------------------------------------------------------
# 2. DATA QUALITY SCORES  (Before vs After)
#    "Before" = data_quality block (pre-clean perspective)
#    "After"  = post-clean re-score on cleaned df
# ----------------------------------------------------------

def _print_quality_comparison(report: dict) -> None:
    _header("DATA QUALITY SCORES: Before vs After Preprocessing")

    dq = report.get("data_quality", {})
    pq = report.get("preprocessing_quality", {})

    lw = 26
    vw = 12

    # Data Quality dimensions
    print(f"\n  Data Quality (pre-clean raw score -> post-clean)\n")
    print(f"  {'Dimension':<{lw}}  {'Before Score':>{vw}}  {'Before Grade':>{vw}}  {'Detail':}")

    dq_dims = [
        ("completeness",   "Completeness  (25%)"),
        ("uniqueness",     "Uniqueness    (15%)"),
        ("validity",       "Validity      (25%)"),
        ("consistency",    "Consistency   (20%)"),
        ("type_integrity", "Type Integrity(15%)"),
    ]
    for key, label in dq_dims:
        dim = dq.get(key, {})
        score = dim.get("score", 0.0)
        grade = _score_to_grade(score)
        detail = _dq_detail(key, dim)
        print(f"  {label:<{lw}}  {score:>{vw}.1f}  {grade:>{vw}}  {detail}")

    overall_before = dq.get("score", 0.0)
    overall_grade  = dq.get("grade", "N/A")
    print(f"  {'OVERALL DATA QUALITY':<{lw}}  {overall_before:>{vw}.1f}  {overall_grade:>{vw}}")

    # Preprocessing Quality dimensions
    print(f"\n\n  Preprocessing Quality (transformation impact)\n")
    print(f"  {'Dimension':<{lw}}  {'Score':>{vw}}  {'Grade':>{vw}}  {'Detail':}")

    pq_dims = [
        ("retention",             "Retention     (30%)"),
        ("stability",             "Stability     (30%)"),
        ("idempotency",           "Idempotency   (20%)"),
        ("missing_improvement",   "Miss. Improve.(10%)"),
        ("duplicate_improvement", "Dup. Reduce.  (10%)"),
    ]
    for key, label in pq_dims:
        dim   = pq.get(key, {})
        score = _pq_dim_score(key, dim)
        grade = _score_to_grade(score)
        detail = _pq_detail(key, dim)
        print(f"  {label:<{lw}}  {score:>{vw}.1f}  {grade:>{vw}}  {detail}")

    overall_pq    = pq.get("score", 0.0)
    overall_pq_gr = pq.get("grade", "N/A")
    print(f"  {'OVERALL PREPROCESSING QUALITY':<{lw}}  {overall_pq:>{vw}.1f}  {overall_pq_gr:>{vw}}")

    # Combined headline
    print(f"\n  {'Data Quality Score':<30}  {overall_before:>6.1f} / 100   Grade: {overall_grade}")
    print(f"  {'Preprocessing Quality Score':<30}  {overall_pq:>6.1f} / 100   Grade: {overall_pq_gr}")


def _score_to_grade(score: float) -> str:
    if score >= 90: return "A"
    if score >= 75: return "B"
    if score >= 60: return "C"
    if score >= 40: return "D"
    return "F"


def _dq_detail(key: str, dim: dict) -> str:
    if key == "completeness":
        return (f"null_cells={dim.get('null_cells', '?')}  "
                f"total_cells={dim.get('total_cells', '?')}  "
                f"null_pct={dim.get('null_pct', 0):.1f}%")
    if key == "uniqueness":
        return (f"dup_rows={dim.get('duplicate_rows', '?')}  "
                f"total_rows={dim.get('total_rows', '?')}")
    if key == "validity":
        return (f"valid={dim.get('valid_rows', '?')}  "
                f"invalid={dim.get('invalid_rows', '?')}  "
                f"invalid_pct={dim.get('invalid_pct', 0):.1f}%")
    if key == "consistency":
        pairs = len(dim.get("violation_pairs", []))
        return f"inconsistent_rows={dim.get('inconsistent_rows', 0)}  pairs_checked={pairs}"
    if key == "type_integrity":
        mm = dim.get("mismatched", [])
        if mm:
            return f"mismatches={len(mm)}: {', '.join(m['column'] for m in mm[:3])}"
        return f"cols={dim.get('total_columns', '?')}  no mismatches"
    return ""


def _pq_dim_score(key: str, dim: dict) -> float:
    if key == "retention":
        return dim.get("score", 0.0)
    if key == "stability":
        return dim.get("score", 100.0)
    if key == "idempotency":
        return dim.get("score", 100.0)
    if key == "missing_improvement":
        after_null = dim.get("after_null_pct", 0.0)
        return min(100.0, 100.0 - after_null)
    if key == "duplicate_improvement":
        before = dim.get("before_dup_count", 0)
        red    = dim.get("reduction_pct", 100.0 if before == 0 else 0.0)
        return red if before > 0 else 100.0
    return 0.0


def _pq_detail(key: str, dim: dict) -> str:
    if key == "retention":
        return (f"initial={dim.get('initial_rows','?')}  "
                f"final={dim.get('final_rows','?')}  "
                f"retained={dim.get('retained_pct',0):.1f}%")
    if key == "stability":
        drifted = [c for c, v in dim.get("per_column", {}).items()
                   if v.get("drift_score", 100) < 90]
        if drifted:
            return f"drifted_cols={len(drifted)}: {', '.join(drifted[:4])}"
        return f"cols_checked={len(dim.get('per_column', {}))}  all stable"
    if key == "idempotency":
        return (f"unchanged_cells={dim.get('unchanged_cells_pct',100):.1f}%  "
                f"unchanged_rows={dim.get('unchanged_rows_pct',100):.1f}%")
    if key == "missing_improvement":
        return (f"before={dim.get('before_null_pct',0):.1f}%  "
                f"after={dim.get('after_null_pct',0):.1f}%  "
                f"diff={dim.get('improvement_pct',0):.1f}%")
    if key == "duplicate_improvement":
        return (f"before={dim.get('before_dup_count','?')}  "
                f"after={dim.get('after_dup_count','?')}  "
                f"reduction={dim.get('reduction_pct',0):.1f}%")
    return ""


# ----------------------------------------------------------
# 3. QUALITY SUMMARY
# ----------------------------------------------------------

def _print_quality_summary(report: dict) -> None:
    qs = report.get("quality_summary", {})
    if not qs:
        return

    _header("QUALITY SUMMARY")

    criticals = qs.get("critical_issues", [])
    warns     = qs.get("warnings", [])
    recs      = qs.get("recommendations", [])

    if criticals:
        print(f"\n  CRITICAL ISSUES ({len(criticals)}):")
        for c in criticals:
            print(f"     {c}")

    if warns:
        print(f"\n  WARNINGS ({len(warns)}):")
        for w in warns:
            print(f"     {w}")

    if recs:
        print(f"\n  RECOMMENDATIONS ({len(recs)}):")
        for r in recs:
            print(f"     {r}")


# ----------------------------------------------------------
# 4. CLEANING STEPS
# ----------------------------------------------------------

def _print_cleaning_steps(report: dict) -> None:
    steps = report.get("steps", [])
    if not steps:
        return

    _header(f"CLEANING STEPS ({len(steps)} events)")
    print()
    for ev in steps:
        step     = ev.get("step", "")
        col      = ev.get("column", "")
        rest     = {k: v for k, v in ev.items() if k not in ("step", "column")}
        rest_str = "  ".join(f"{k}={v}" for k, v in rest.items())
        col_part = f"  [{col}]" if col else ""
        print(f"    * {step:<40}{col_part:<28}  {rest_str}")


# ----------------------------------------------------------
# 5. COLUMN PROFILES
# ----------------------------------------------------------

def _print_column_profiles(report: dict) -> None:
    profiles = report.get("column_profiles", {})
    if not profiles:
        return

    _header("COLUMN PROFILES (pre-clean snapshot)")
    print(f"\n  {'Column':<30} {'dtype':<16} {'null%':>7} {'cardinality':>13} {'unique%':>9}")

    for col, p in profiles.items():
        print(
            f"  {col:<30} {p['dtype']:<16}"
            f" {p['null_pct']:>6.1f}%"
            f" {p['cardinality']:>13}"
            f" {p['unique_pct']:>8.1f}%"
        )
        if "mean" in p:
            print(
                f"  {'':30} {'':16}"
                f"  min={p.get('min')}  max={p.get('max')}"
                f"  mean={p.get('mean')}  std={p.get('std')}"
                f"  zeros={p.get('n_zeros')}  neg={p.get('n_neg')}"
            )
        elif "top_values" in p:
            tv = ", ".join(
                f"{v}({c})"
                for v, c in zip(p["top_values"], p["top_counts"])
            )
            print(f"  {'':30} top -> {tv}")
        if p.get("has_mixed_types"):
            print(f"  {'':30} warning: mixed types: {p.get('value_types')}")


# ==========================================================
# FILE LOADER
# ==========================================================

def load_file(file_path: Path) -> "pd.DataFrame | None":
    ext = file_path.suffix.lower()
    if ext == ".csv":
        return pd.read_csv(file_path)
    if ext in (".xls", ".xlsx"):
        return pd.read_excel(file_path)
    return None


# ==========================================================
# PROCESS FILE
# ==========================================================

def process_file(file_path: Path) -> None:
    print(f"\nFILE: {file_path.name}")

    try:
        df = load_file(file_path)
        if df is None:
            print("  Unsupported file type - skipped.")
            return

        before_metrics = collect_metrics(df)

        cleaned_df, report = preprocess_with_report(df.copy(), COMP)

        after_metrics = collect_metrics(cleaned_df)

        # 1 - Count metrics: before vs after
        _section("SECTION 1: COUNT METRICS")
        _print_count_comparison(before_metrics, after_metrics)

        # 2 - Quality scores: before vs after
        _section("SECTION 2: QUALITY SCORES")
        _print_quality_comparison(report)

        # 3 - Quality summary: critical issues / warnings / recommendations
        _section("SECTION 3: QUALITY SUMMARY")
        _print_quality_summary(report)

        # 4 - Step-by-step cleaning log
        _section("SECTION 4: CLEANING STEPS")
        _print_cleaning_steps(report)

        # 5 - Column profiles (pre-clean)
        _section("SECTION 5: COLUMN PROFILES")
        _print_column_profiles(report)

        # Save processed file
        out = file_path.with_name(f"{file_path.stem}_processed.csv")
        cleaned_df.to_csv(out, index=False)
        print(f"\n  Saved -> {out}\n")

    except Exception as e:
        import traceback
        print(f"  ERROR: {e}")
        traceback.print_exc()


# ==========================================================
# MAIN
# ==========================================================

if __name__ == "__main__":
    files: list[Path] = []
    files.extend(SOURCE_FOLDER.glob("*.csv"))
    files.extend(SOURCE_FOLDER.glob("*.xls"))
    files.extend(SOURCE_FOLDER.glob("*.xlsx"))

    if not files:
        print(f"No CSV/Excel files found in:\n  {SOURCE_FOLDER}")
    else:
        print(f"Found {len(files)} file(s) in {SOURCE_FOLDER}")
        for f in sorted(files):
            process_file(f)
