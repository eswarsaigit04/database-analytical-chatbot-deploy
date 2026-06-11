"""
pipeline/description_generator.py
==================================
LLM-powered description generator for database tables and their columns.

Reads a list of raw table metadata dicts (from SchemaExtractor), calls the LLM
once per table to produce human-readable descriptions, then merges the results
back into the full metadata.

Progress is written to disk after every table so no work is lost if the process
is interrupted.
"""

import os
import json
import copy
import traceback
from typing import List, Dict

from agents.llm_calls.global_llm_call import call_llm
from utils.logger import logger


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

_TABLE_DESCRIPTION_SYSTEM = """
You are a senior database documentation expert.
Given raw metadata for a single database table, write clear, concise descriptions
for the table itself and for every column listed.

Return ONLY a valid JSON object — no markdown, no extra text — in exactly this shape:
{
  "table_name": "<exact table name>",
  "description": "One sentence describing what this table stores and its business purpose.",
  "columns": {
    "<column_name>": "One sentence describing what this column represents.",
    "<column_name>": "..."
  }
}

Rules:
- Every column provided in the input MUST appear as a key in "columns".
- Keep descriptions factual and grounded in the sample data and unique values shown.
- Do not invent fields or add any keys beyond the schema above.
"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_human_prompt(table: Dict) -> str:
    """Builds a compact plain-text prompt from a table metadata dict."""
    lines = [
        f"Table: {table['table_name']}  "
        f"(db_type: {table.get('db_type', '')}, schema: {table.get('schema_name', '')})",
        "",
        "Columns:",
    ]

    for col in table.get("columns", []):
        col_name = col["name"]
        col_type = col.get("type", "")
        flags = []
        if col.get("is_pk"):
            flags.append("PK")
        fk_table  = col.get("foreign_key_table")
        fk_col    = col.get("foreign_key_column")
        if fk_table:
            flags.append(f"FK → {fk_table}.{fk_col}")

        flag_str = f"  [{', '.join(flags)}]" if flags else ""

        extras = []
        unique_preview  = col.get("unique_values", [])[:5]
        sample_preview  = col.get("sample_values", [])[:5]
        if unique_preview:
            extras.append(f"unique values: {', '.join(str(v) for v in unique_preview)}")
        if sample_preview:
            extras.append(f"sample values: {', '.join(str(v) for v in sample_preview)}")

        extra_str = f"  {' | '.join(extras)}" if extras else ""
        lines.append(f"  - {col_name} ({col_type}){flag_str}{extra_str}")

    return "\n".join(lines)


def _parse_llm_response(raw: str) -> Dict:
    """Strips optional markdown fences and parses JSON. Returns {} on failure."""
    text = raw.strip()
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0].strip()
    elif "```" in text:
        text = text.split("```")[1].split("```")[0].strip()
    try:
        return json.loads(text)
    except Exception as e:
        logger.warning(f"DescriptionGenerator: Failed to parse LLM response — {e}")
        return {}


# ---------------------------------------------------------------------------
# Main public function
# ---------------------------------------------------------------------------

def generate_descriptions(
    tables: List[Dict],
    org_id: str,
    db_id: str,
    output_dir: str = None,
) -> List[Dict]:
    """
    Calls the LLM once per table to get descriptions, merges them into the
    full raw metadata, and writes progress to disk after each table.

    Args:
        tables:     List of table metadata dicts from SchemaExtractor.
        org_id:     Organization identifier — used to resolve the output folder.
        db_id:      Database identifier — used as the output filename prefix.
        output_dir: Where to save {db_id}_desc.json. Defaults to
                    pipeline/schema_data/{org_id}/ relative to this file.

    Returns:
        Enriched list of table metadata dicts (same structure, with descriptions).
    """
    if output_dir is None:
        _here = os.path.dirname(os.path.abspath(__file__))
        output_dir = os.path.join(_here, "schema_data", org_id)

    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, f"{db_id}_desc.json")

    enriched: List[Dict] = []

    for raw_table in tables:
        table_name = raw_table.get("table_name", "?")
        logger.info(f"DescriptionGenerator: Generating descriptions for '{table_name}'")

        # Deep-copy so original data is always preserved
        merged = copy.deepcopy(raw_table)

        try:
            human_prompt = _build_human_prompt(raw_table)
            sys_chars    = len(_TABLE_DESCRIPTION_SYSTEM)
            hum_chars    = len(human_prompt)
            logger.info(
                f"[SchemaDescription] table='{table_name}' | "
                f"system={sys_chars} chars | schema_prompt={hum_chars} chars | "
                f"estimated_input≈{(sys_chars + hum_chars) // 4} tokens"
            )
            raw_response  = call_llm(
                _TABLE_DESCRIPTION_SYSTEM,
                human_prompt,
                step_name=f"SchemaDescription:{table_name}",
                max_tokens=1024,
            )
            llm_result    = _parse_llm_response(raw_response)

            if not llm_result:
                logger.warning(
                    f"DescriptionGenerator: Empty/invalid LLM response for "
                    f"'{table_name}' — saving without descriptions."
                )
            else:
                merged["description"] = llm_result.get("description", "")
                col_descs: Dict = llm_result.get("columns", {})
                for col in merged.get("columns", []):
                    col["description"] = col_descs.get(col["name"], "")
                logger.info(
                    f"DescriptionGenerator: Descriptions merged for '{table_name}'."
                )

        except Exception as e:
            logger.warning(
                f"DescriptionGenerator: LLM call failed for '{table_name}' — {e}. "
                f"Saving without descriptions."
            )
            logger.error(traceback.format_exc())

        enriched.append(merged)

        # Write after every table — never lose progress
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(enriched, f, indent=2, default=str)

    logger.info(
        f"DescriptionGenerator: Complete. {len(enriched)} tables written to '{output_path}'"
    )
    return enriched
