"""
pipeline/entity_detector.py
==================================
LLM-powered entity detector for database columns.

Analyzes columns to determine their semantic_type and whether they are identifiers.
"""

import os
import json
import copy
import traceback
from typing import List, Dict

from agents.llm_calls.global_llm_call import call_llm
from utils.logger import logger
from prompts.loader import load


_ENTITIES_SYSTEM = load("pipeline/entities.txt")


def _build_human_prompt(table: Dict) -> str:
    """Builds a compact plain-text prompt from a table metadata dict."""
    lines = [
        f"Table: {table['table_name']}  "
        f"(db_type: {table.get('db_type', '')}, schema: {table.get('schema_name', '')})",
        f"Total Rows: {table.get('table_details', {}).get('total_rows', 0)}",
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
            flags.append(f"FK -> {fk_table}.{fk_col}")

        flag_str = f"  [{', '.join(flags)}]" if flags else ""

        extras = [
            f"distinct_count: {col.get('distinct_count', 'unknown')}"
        ]
        sample_preview  = col.get("sample_values", [])[:5]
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
        logger.warning(f"EntityDetector: Failed to parse LLM response — {e}")
        return {}


def detect_entities(
    tables: List[Dict],
    org_id: str,
    db_id: str,
    output_dir: str = None,
) -> List[Dict]:
    """
    Calls the LLM once per table to detect column semantic types and identifiers,
    merging the results back into the table dicts and writing the final result to disk.
    """
    if output_dir is None:
        _here = os.path.dirname(os.path.abspath(__file__))
        output_dir = os.path.join(_here, "schema_data", org_id)

    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, f"{db_id}_desc.json")

    enriched = []

    for table in tables:
        table_name = table.get("table_name", "")
        merged = copy.deepcopy(table)

        # Initialize defaults
        for col in merged.get("columns", []):
            col["semantic_type"] = "text"
            col["is_identifier"] = False

        logger.info(f"EntityDetector: Detecting entities for '{table_name}'")

        try:
            prompt = _build_human_prompt(table)
            response = call_llm(
                _ENTITIES_SYSTEM,
                prompt,
                step_name=f"EntityDetection:{table_name}",
                max_tokens=1024,
            )

            if not response:
                logger.warning(
                    f"EntityDetector: Empty/invalid LLM response for "
                    f"'{table_name}' — saving with defaults."
                )
                enriched.append(merged)
                continue

            llm_result = _parse_llm_response(response)
            col_results = llm_result.get("columns", {})

            for col in merged.get("columns", []):
                col_name = col["name"]
                res = col_results.get(col_name, {})
                
                # Update properties
                col["semantic_type"] = res.get("semantic_type", "text")
                col["is_identifier"] = bool(res.get("is_identifier", False))

            logger.info(f"EntityDetector: Entities merged for '{table_name}'.")

        except Exception as e:
            logger.error(
                f"EntityDetector: LLM call failed for '{table_name}' — {e}. "
                f"Saving with defaults."
            )
            logger.error(traceback.format_exc())

        enriched.append(merged)

    # Write the fully enriched schema back to disk
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(enriched, f, indent=2, default=str)

    logger.info(f"EntityDetector: Complete. {len(enriched)} tables written to '{output_path}'")
    return enriched
