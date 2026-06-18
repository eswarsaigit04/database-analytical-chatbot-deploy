"""
pipeline/local_extractor.py
============================
Helper to extract metadata schema, sample rows, and unique/sample values
from local dataset storage files (CSV, XLSX, XLS) using pandas.
"""

import os
import re
import pandas as pd
from typing import List, Dict, Any
from utils.logger import logger
from storage.schema_setup import MAX_CATEGORICAL_DISTINCT, MAX_UNIQUE_VALUES_STORED

def sanitize_table_name(name: str) -> str:
    """Sanitize filename/sheetname for table name representation."""
    name = name.strip()
    name = re.sub(r'[^a-zA-Z0-9_]', '_', name)
    name = name.lower()
    name = re.sub(r'_+', '_', name)
    return name.strip('_')

def map_pandas_type(dtype) -> str:
    """Map pandas/numpy data type string to standard database data type."""
    s = str(dtype).lower()
    if 'int' in s:
        return 'bigint'
    elif 'float' in s or 'double' in s or 'decimal' in s:
        return 'double'
    elif 'datetime' in s or 'timestamp' in s:
        return 'timestamp'
    elif 'bool' in s:
        return 'boolean'
    else:
        return 'text'

def process_dataframe(df: pd.DataFrame, table_name: str, org_id: str, db_type: str) -> Dict[str, Any]:
    """Inspects a DataFrame to extract columns metadata and sample rows."""
    df = df.copy()
    orig_cols = df.columns.tolist()
    sanitized_cols = [str(c).strip() if str(c) not in ('', 'nan') else f'col_{i}'
                      for i, c in enumerate(orig_cols)]
    df.columns = sanitized_cols

    columns = []
    for col, dt in zip(df.columns, df.dtypes):
        # Convert text-based date/time columns to datetime type if pattern matches
        if 'date' in col.lower() or 'time' in col.lower():
            try:
                converted = pd.to_datetime(df[col], errors='coerce', format='mixed')
                if converted.notna().sum() > 0:
                    df[col] = converted
                    dt = df[col].dtype
            except Exception:
                pass

        mapped_type = map_pandas_type(dt)
        nullable = bool(df[col].isnull().any())

        # Sample values
        non_null_series = df[col].dropna()
        sample_values = [str(x) for x in non_null_series.head(5).tolist()]

        # Categorical check
        is_categorical = False
        unique_values = []
        if mapped_type in ('text', 'boolean'):
            try:
                n_unique = non_null_series.nunique()
                if n_unique <= MAX_CATEGORICAL_DISTINCT:
                    is_categorical = True
                    unique_values = [str(x) for x in non_null_series.unique()[:MAX_UNIQUE_VALUES_STORED]]
            except Exception:
                pass

        columns.append({
            "name": col,
            "type": mapped_type,
            "nullable": nullable,
            "is_pk": False,
            "foreign_key_table": None,
            "foreign_key_column": None,
            "description": "",
            "is_categorical": is_categorical,
            "unique_values": unique_values,
            "sample_values": sample_values
        })

    # Sample rows
    sample_rows = []
    try:
        df_head = df.head(5)
        for row in df_head.to_dict(orient="records"):
            sanitized_row = {}
            for k, v in row.items():
                if pd.isnull(v):
                    sanitized_row[k] = None
                elif isinstance(v, pd.Timestamp):
                    sanitized_row[k] = v.isoformat()
                else:
                    sanitized_row[k] = v
            sample_rows.append(sanitized_row)
    except Exception as e:
        logger.warning(f"Failed to build sample rows for {table_name}: {e}")

    return {
        "table_name": table_name,
        "org_id": org_id,
        "db_type": db_type,
        "description": "",
        "sample_rows": sample_rows,
        "columns": columns
    }

def extract_local_metadata(storage_dir: str, org_id: str) -> List[Dict[str, Any]]:
    """Reads all dataset files (CSV, Excel) in storage_dir and extracts their schemas."""
    if not os.path.exists(storage_dir):
        logger.warning(f"Local storage directory does not exist: {storage_dir}")
        return []

    files = []
    for f in os.listdir(storage_dir):
        if f.lower().endswith(('.csv', '.xlsx', '.xls')):
            files.append(os.path.join(storage_dir, f))

    results = []
    for filepath in sorted(files):
        filename = os.path.basename(filepath)
        ext = os.path.splitext(filename)[1].lower()
        logger.info(f"local_extractor: Processing file {filename}")

        db_type = "csv_file" if ext == ".csv" else "xlsx_file"

        try:
            if ext == '.csv':
                df = None
                for enc in ['utf-8', 'windows-1252', 'latin-1']:
                    try:
                        df = pd.read_csv(filepath, encoding=enc, low_memory=False)
                        break
                    except UnicodeDecodeError:
                        continue
                if df is None:
                    logger.error(f"local_extractor: Could not read CSV file {filename} with any encoding.")
                    continue
                if df.empty:
                    logger.warning(f"local_extractor: CSV file {filename} is empty.")
                    continue

                table_name = sanitize_table_name(os.path.splitext(filename)[0])
                table_meta = process_dataframe(df, table_name, org_id, db_type)
                results.append(table_meta)

            elif ext in ('.xlsx', '.xls'):
                xl = pd.ExcelFile(filepath)
                base_name = sanitize_table_name(os.path.splitext(filename)[0])
                sheets = xl.sheet_names
                
                if len(sheets) == 1:
                    df = xl.parse(sheets[0])
                    if not df.empty:
                        table_meta = process_dataframe(df, base_name, org_id, db_type)
                        results.append(table_meta)
                else:
                    for sheet in sheets:
                        df = xl.parse(sheet)
                        if df.empty:
                            logger.warning(f"local_extractor: Sheet '{sheet}' in {filename} is empty.")
                            continue
                        sheet_san = sanitize_table_name(sheet)
                        table_name = sheet_san if sheet_san else base_name
    
                        table_meta = process_dataframe(df, table_name, org_id, db_type)
                        results.append(table_meta)

        except Exception as e:
            logger.error(f"local_extractor: Error processing {filename} — {e}")

    return results
