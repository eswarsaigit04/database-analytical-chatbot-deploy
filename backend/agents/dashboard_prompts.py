from typing import Dict
from prompts.loader import load, load_json

# ---------------------------------------------------------------------------
# Call 1 — Domain Detection
# ---------------------------------------------------------------------------
DOMAIN_DETECTION_SYSTEM_PROMPT: str = load("dashboard_prompts/call1_domain_detection.txt")
DOMAIN_HINT: Dict[str, str] = load_json("dashboard_prompts/call1_domain_hints.json")

# ---------------------------------------------------------------------------
# Call 2 — Planner
# ---------------------------------------------------------------------------
SCHEMA_STRUCTURAL_HINT: str = load("dashboard_prompts/call2_schema_hint.txt")
PLANNER_SYSTEM_PROMPT: str = load("dashboard_prompts/call2_planner.txt")
DASHBOARD_SYSTEM_PROMPT: str = load("dashboard_prompts/call2_main.txt")

# ---------------------------------------------------------------------------
# Call 3 — SQL Writer
# ---------------------------------------------------------------------------
SQL_WRITER_SYSTEM_PROMPT: str = load("dashboard_prompts/call3_sql_writer.txt")

# ---------------------------------------------------------------------------
# Dialect variants — appended at runtime via .format(schema_name=...)
# ---------------------------------------------------------------------------
_DIALECTS = ["postgresql", "mysql", "sqlite", "oracle"]

DIALECT_SQL_RULES: Dict[str, str] = {
    "postgresql": load("dashboard_prompts/dialects/postgresql/sql_rules.txt"),
    "mysql":      load("dashboard_prompts/dialects/mysql/sql_rules.txt"),
    "sqlite":     load("dashboard_prompts/dialects/sqlite/sql_rules.txt"),
    "oracledb":   load("dashboard_prompts/dialects/oracle/sql_rules.txt"),
}

DIALECT_FORMAT_EXAMPLE: Dict[str, str] = {
    "postgresql": load("dashboard_prompts/dialects/postgresql/format_example.txt"),
    "mysql":      load("dashboard_prompts/dialects/mysql/format_example.txt"),
    "sqlite":     load("dashboard_prompts/dialects/sqlite/format_example.txt"),
    "oracledb":   load("dashboard_prompts/dialects/oracle/format_example.txt"),
}
