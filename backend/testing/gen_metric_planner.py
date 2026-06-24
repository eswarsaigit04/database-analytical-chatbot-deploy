"""
scratch/gen_metric_planner.py
==============================
Batch script: scans a folder for CSV/Excel files, runs domain detection and
metric planning on each, and writes a combined output file containing:
  - file_name
  - domain
  - metric JSON (components list)

Run from the backend/ directory:
    python scratch/gen_metric_planner.py
    python scratch/gen_metric_planner.py --input-dir path/to/folder
    python scratch/gen_metric_planner.py --input-dir path/to/folder --db-type mysql --schema mydb

Output: scratch/temp/metric_planner_output.txt
"""

import sys
import os
import json
import argparse
from datetime import datetime

# ── backend root on sys.path ───────────────────────────────────────────────────
_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))

import pandas as pd
from pipeline.local_extractor import process_dataframe, sanitize_table_name
from agents.dashboard_agent import (
    _detect_domain_llm,
    _plan_dashboard_llm,
    _format_schema_for_prompt,
    _build_relationships_block,
)

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TEMP_DIR    = os.path.join(_SCRIPT_DIR, "temp")
os.makedirs(TEMP_DIR, exist_ok=True)

SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xls"}


# ── File loader ────────────────────────────────────────────────────────────────

def load_file(filepath: str) -> list:
    ext  = os.path.splitext(filepath)[1].lower()
    base = sanitize_table_name(os.path.splitext(os.path.basename(filepath))[0])
    tables = []

    if ext == ".csv":
        df = None
        for enc in ["utf-8", "windows-1252", "latin-1"]:
            try:
                df = pd.read_csv(filepath, encoding=enc, low_memory=False)
                break
            except UnicodeDecodeError:
                continue
        if df is None or df.empty:
            raise ValueError(f"Could not read or empty CSV: {filepath}")
        tables.append(process_dataframe(df, base, "scratch", "csv_file"))

    elif ext in (".xlsx", ".xls"):
        xl = pd.ExcelFile(filepath)
        for sheet in xl.sheet_names:
            df = xl.parse(sheet)
            if df.empty:
                continue
            sname = sanitize_table_name(sheet) or base
            tables.append(process_dataframe(df, sname, "scratch", "xlsx_file"))

    else:
        raise ValueError(f"Unsupported extension: {ext}")

    if not tables:
        raise ValueError("No tables extracted from file.")
    return tables


# ── Process one file ───────────────────────────────────────────────────────────

def process_file(filepath: str, db_type: str, schema: str) -> dict:
    """Returns dict with file_name, domain, components (or error)."""
    file_name = os.path.basename(filepath)
    print(f"\n  ┌─ {file_name}")

    try:
        tables = load_file(filepath)
        print(f"  │  Tables: {[t['table_name'] for t in tables]}")

        domain, _ = _detect_domain_llm(tables)
        print(f"  │  Domain: {domain}")

        schema_text        = _format_schema_for_prompt(tables)
        relationships_text = _build_relationships_block(tables)

        plan, plan_usage = _plan_dashboard_llm(
            domain=domain,
            db_type=db_type,
            schema_name=schema,
            db_context={},
            schema_text=schema_text,
            relationships_text=relationships_text,
        )
        print(f"  │  Tokens: {plan_usage}")

        components = (plan or {}).get("components", [])
        if not isinstance(components, list):
            components = []

        print(f"  └─ {len(components)} components generated")
        return {"file_name": file_name, "domain": domain, "components": components, "error": None}

    except Exception as e:
        print(f"  └─ ERROR: {e}")
        return {"file_name": file_name, "domain": None, "components": None, "error": str(e)}


# ── Write output ───────────────────────────────────────────────────────────────

def write_output(results: list, out_path: str) -> None:
    lines = []
    lines.append("=" * 100)
    lines.append("  METRIC PLANNER BATCH OUTPUT")
    lines.append(f"  Generated: {datetime.utcnow().isoformat()} UTC")
    lines.append(f"  Files processed: {len(results)}")
    lines.append("=" * 100)

    for i, r in enumerate(results, 1):
        lines.append("")
        lines.append(f"{'─' * 100}")
        lines.append(f"  [{i}/{len(results)}]  FILE: {r['file_name']}")
        lines.append(f"{'─' * 100}")
        lines.append(f"  file_name : {r['file_name']}")
        lines.append(f"  domain    : {r['domain'] or 'N/A'}")
        lines.append("")

        if r["error"]:
            lines.append(f"  ERROR     : {r['error']}")
        elif r["components"] is not None:
            lines.append(f"  metrics   : ({len(r['components'])} components)")
            pretty = json.dumps(r["components"], indent=4, default=str)
            for cline in pretty.splitlines():
                lines.append("    " + cline)
        else:
            lines.append("  metrics   : NULL")

    lines.append("")
    lines.append("=" * 100)
    lines.append(f"  END  ({len(results)} files)")
    lines.append("=" * 100)

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Batch metric planner: processes all CSV/Excel files in a folder."
    )
    parser.add_argument(
        "--input-dir",
        default=os.path.join(_SCRIPT_DIR, "datasets"),
        help=f"Folder to scan for CSV/Excel files (default: testing/datasets/)",
    )
    parser.add_argument("--db-type", default="postgresql", help="DB type hint for the prompt (default: postgresql)")
    parser.add_argument("--schema",  default="public",     help="Schema name hint (default: public)")
    args = parser.parse_args()

    input_dir = os.path.abspath(args.input_dir)
    if not os.path.isdir(input_dir):
        print(f"ERROR: Not a directory: {input_dir}")
        sys.exit(1)

    # Collect all supported files
    files = sorted(
        os.path.join(input_dir, f)
        for f in os.listdir(input_dir)
        if os.path.splitext(f)[1].lower() in SUPPORTED_EXTENSIONS
    )

    if not files:
        print(f"No CSV/Excel files found in: {input_dir}")
        sys.exit(0)

    print(f"Found {len(files)} file(s) in: {input_dir}")
    for f in files:
        print(f"  • {os.path.basename(f)}")

    # Process each file
    results = [process_file(f, args.db_type, args.schema) for f in files]

    # Write combined output
    out_path = os.path.join(TEMP_DIR, "metric_planner_output.txt")
    write_output(results, out_path)

    ok    = sum(1 for r in results if not r["error"])
    failed = len(results) - ok
    print(f"\n✓ Done — {ok} succeeded, {failed} failed")
    print(f"  Output: {out_path}")


if __name__ == "__main__":
    main()
