"""
schema_setup.py
===============
Defines the canonical JSON schema for table metadata and documents
the three ChromaDB collections used for semantic retrieval.

This file serves as the single source of truth for:
  1. The metadata JSON format that P2 (pipeline) must produce
  2. The ChromaDB collection structures that VectorStore indexes into
  3. Validation helpers used before indexing

─────────────────────────────────────────────────────────────────────────────
METADATA JSON FORMAT (one object per table)
─────────────────────────────────────────────────────────────────────────────

[
  {
    "table_name":  "matters",          # (str, required) exact DB table name
    "org_id":      "org_abc",          # (str, required) organization identifier
    "db_id":       "db_001",           # (str, required) registered database identifier
    "db_type":     "postgresql",       # (str, required) postgresql|mysql|oracledb|sqlite
    "schema_name": "legal_saas",       # (str, required) DB schema/namespace name
    "description": "Stores all legal matters...",  # (str) LLM-generated table description

    "sample_rows": [                   # (list[dict]) first 5 rows from the table
      { "id": 1, "name": "Case A", "status": "open" }
    ],

    "columns": [
      {
        "name":               "id",         # (str, required) column name
        "type":               "integer",    # (str, required) data type from DB
        "nullable":           false,        # (bool) whether the column is nullable
        "is_pk":              true,         # (bool) is this a primary key?
        "foreign_key_table":  null,         # (str|null) referenced table name if FK
        "foreign_key_column": null,         # (str|null) referenced column name if FK
        "description":        "PK for matter.",  # (str) LLM-generated column description
        "is_categorical":     false,        # (bool) true for text/enum/bool columns with limited values
        "unique_values":      []            # (list[str]) up to 50 unique values for categorical cols
      },
      {
        "name":               "status",
        "type":               "text",
        "nullable":           true,
        "is_pk":              false,
        "foreign_key_table":  null,
        "foreign_key_column": null,
        "description":        "Current lifecycle status of the matter.",
        "is_categorical":     true,
        "unique_values":      ["open", "closed", "pending", "draft", "archived"]
      },
      {
        "name":               "org_id",
        "type":               "uuid",
        "nullable":           false,
        "is_pk":              false,
        "foreign_key_table":  "organizations",   # FK → organizations.id
        "foreign_key_column": "id",
        "description":        "Organization that owns this matter.",
        "is_categorical":     false,
        "unique_values":      []
      }
    ]
  }
]

─────────────────────────────────────────────────────────────────────────────
CHROMADB COLLECTION STRUCTURES
─────────────────────────────────────────────────────────────────────────────

Collection 1: table_metadata
  Purpose   : One document per table. Used to find relevant tables.
  ID format : {org_id}__{db_id}__{table_name}
  document  : "Table: {table_name}. Description: {description}"
  metadata  : {
      "table_name": str,
      "org_id":     str,
      "db_id":      str,
      "json_data":  str   ← full table metadata dict serialized as JSON string
  }

Collection 2: column_metadata
  Purpose   : One document per column. Used to find relevant columns.
  ID format : {org_id}__{db_id}__{table_name}.{column_name}
  document  : "Column: {col_name} in Table: {table_name}. Type: {type}. {description}"
  metadata  : {
      "table_name":  str,
      "column_name": str,
      "org_id":      str,
      "db_id":       str,
      "json_data":   str   ← full column dict serialized as JSON string
  }

Collection 3: value_metadata
  Purpose   : One document per unique categorical value. Used for value matching
              (e.g. "open matters" → status = 'open').
  ID format : {org_id}__{db_id}__{table_name}.{column_name}.{value}
  document  : "Value: {value} in Column: {column_name} (Table: {table_name})"
  metadata  : {
      "table_name":  str,
      "column_name": str,
      "value":       str,
      "org_id":      str,
      "db_id":       str
  }
"""

from typing import List, Dict, Any
from utils.logger import logger


# ---------------------------------------------------------------------------
# Required fields for validation
# ---------------------------------------------------------------------------

_REQUIRED_TABLE_FIELDS = {"table_name", "org_id", "db_id", "db_type", "schema_name"}

_REQUIRED_COLUMN_FIELDS = {"name", "type"}


# ---------------------------------------------------------------------------
# A column is treated as categorical (eligible for value indexing) if:
#   - data_type is text-like OR boolean
#   - AND the number of distinct values is ≤ MAX_CATEGORICAL_DISTINCT
# ---------------------------------------------------------------------------

CATEGORICAL_TYPES = {
    "text", "varchar", "character varying", "char", "character",
    "boolean", "bool", "enum", "user-defined", "nvarchar", "nchar",
    "tinytext", "mediumtext", "longtext", "clob",
    "varchar2",   # Oracle
}

MAX_CATEGORICAL_DISTINCT = 100   # columns with > 100 distinct values are NOT indexed
MAX_UNIQUE_VALUES_STORED  = 50   # store at most 50 unique values per categorical column


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_table_metadata(tables: List[Dict]) -> List[str]:
    """
    Validates a list of table metadata dicts before indexing.

    Returns a list of error strings (empty list = valid).
    """
    errors = []

    if not isinstance(tables, list):
        return ["Top-level structure must be a JSON array of table objects."]

    for i, table in enumerate(tables):
        prefix = f"Table[{i}] '{table.get('table_name', '?')}'"

        # Check required top-level fields
        missing = _REQUIRED_TABLE_FIELDS - set(table.keys())
        if missing:
            errors.append(f"{prefix}: Missing required fields: {missing}")

        # Check columns
        columns = table.get("columns", [])
        if not isinstance(columns, list):
            errors.append(f"{prefix}: 'columns' must be a list.")
            continue

        for j, col in enumerate(columns):
            col_prefix = f"{prefix} → Column[{j}] '{col.get('name', '?')}'"
            missing_col = _REQUIRED_COLUMN_FIELDS - set(col.keys())
            if missing_col:
                errors.append(f"{col_prefix}: Missing required fields: {missing_col}")

    return errors


def is_categorical(col: Dict[str, Any]) -> bool:
    """
    Returns True if a column should have its unique values indexed.
    A column is categorical if its data type is text-like/boolean.
    Strips precision suffixes, e.g. varchar(255) → varchar.
    """
    raw_type = str(col.get("type", "")).lower().strip()
    base_type = raw_type.split("(")[0].strip()
    return base_type in CATEGORICAL_TYPES


def build_empty_column(name: str, col_type: str) -> Dict:
    """
    Returns a minimal valid column dict with all fields set to defaults.
    Useful for P2 (pipeline) when constructing metadata from scratch.
    """
    return {
        "name":               name,
        "type":               col_type,
        "nullable":           True,
        "is_pk":              False,
        "foreign_key_table":  None,
        "foreign_key_column": None,
        "description":        "",
        "is_categorical":     is_categorical({"type": col_type}),
        "unique_values":      []
    }


def build_empty_table(
    table_name: str,
    org_id: str,
    db_id: str,
    db_type: str,
    schema_name: str
) -> Dict:
    """
    Returns a minimal valid table metadata dict.
    Useful for P2 (pipeline) as the starting template before enrichment.
    """
    return {
        "table_name":  table_name,
        "org_id":      org_id,
        "db_id":       db_id,
        "db_type":     db_type,
        "schema_name": schema_name,
        "description": "",
        "sample_rows": [],
        "columns":     []
    }


# ---------------------------------------------------------------------------
# Pipeline builder helpers  (used by pipeline/extractor.py)
# ---------------------------------------------------------------------------

def build_column_metadata(
    name: str,
    data_type: str,
    nullable: bool = True,
    is_pk: bool = False,
    fk_table=None,
    fk_column=None,
    description: str = "",
) -> Dict:
    """
    Constructs a canonical column metadata dict with all required fields.
    Used by SchemaExtractor when building raw metadata before LLM enrichment.
    unique_values and sample_values are populated later by the extractor.
    """
    base_type = str(data_type).lower().split("(")[0].strip()
    return {
        "name":               name,
        "type":               data_type,
        "nullable":           nullable,
        "is_pk":              is_pk,
        "foreign_key_table":  fk_table,
        "foreign_key_column": fk_column,
        "description":        description,
        "is_categorical":     base_type in CATEGORICAL_TYPES,
        "unique_values":      [],
        "sample_values":      [],
    }


def build_table_metadata(
    table_name: str,
    org_id: str,
    db_id: str,
    db_type: str,
    schema_name: str,
    description: str = "",
) -> Dict:
    """
    Constructs a canonical table metadata dict.
    Used by SchemaExtractor as the starting template before column extraction
    and LLM description enrichment.
    """
    return {
        "table_name":  table_name,
        "org_id":      org_id,
        "db_id":       db_id,
        "db_type":     db_type,
        "schema_name": schema_name,
        "description": description,
        "sample_rows": [],
        "columns":     [],
    }


# ---------------------------------------------------------------------------

COLLECTION_TABLES  = "table_metadata"
COLLECTION_COLUMNS = "column_metadata"
COLLECTION_VALUES  = "value_metadata"

ALL_COLLECTIONS = [COLLECTION_TABLES, COLLECTION_COLUMNS, COLLECTION_VALUES]


def make_table_id(org_id: str, db_id: str, table_name: str) -> str:
    """Namespaced ChromaDB document ID for a table entry."""
    return f"{org_id}__{db_id}__{table_name}"


def make_column_id(org_id: str, db_id: str, table_name: str, col_name: str) -> str:
    """Namespaced ChromaDB document ID for a column entry."""
    return f"{org_id}__{db_id}__{table_name}.{col_name}"


def make_value_id(org_id: str, db_id: str, table_name: str, col_name: str, value: str) -> str:
    """Namespaced ChromaDB document ID for a categorical value entry."""
    return f"{org_id}__{db_id}__{table_name}.{col_name}.{value}"
