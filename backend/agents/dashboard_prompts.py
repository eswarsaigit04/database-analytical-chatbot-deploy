from typing import Dict
from prompts.loader import load

# ---------------------------------------------------------------------------
# Call 1 — Domain Detection
# ---------------------------------------------------------------------------
DOMAIN_DETECTION_SYSTEM_PROMPT: str = load("agents/dashboard/domain_detector.txt")

# ---------------------------------------------------------------------------
# Call 2 — Planner
# ---------------------------------------------------------------------------
SCHEMA_STRUCTURAL_HINT: str = load("agents/dashboard/schema_hint.txt")
PLANNER_SYSTEM_PROMPT: str = load("agents/dashboard/metric_planner.txt")
DASHBOARD_SYSTEM_PROMPT: str = load("agents/dashboard/dashboard_builder.txt")

# ---------------------------------------------------------------------------
# Call 3 — SQL Writer
# ---------------------------------------------------------------------------
SQL_WRITER_SYSTEM_PROMPT: str = load("agents/dashboard/sql_writer.txt")

# ---------------------------------------------------------------------------
# Dialect variants — appended at runtime via .format(schema_name=...)
# ---------------------------------------------------------------------------
_DIALECTS = ["postgresql", "mysql", "sqlite", "oracle"]

DIALECT_SQL_RULES: Dict[str, str] = {
    "postgresql": load("agents/dashboard/dialects/postgresql/sql_rules.txt"),
    "mysql":      load("agents/dashboard/dialects/mysql/sql_rules.txt"),
    "sqlite":     load("agents/dashboard/dialects/sqlite/sql_rules.txt"),
    "oracledb":   load("agents/dashboard/dialects/oracle/sql_rules.txt"),
}

DIALECT_FORMAT_EXAMPLE: Dict[str, str] = {
    "postgresql": load("agents/dashboard/dialects/postgresql/format_example.txt"),
    "mysql":      load("agents/dashboard/dialects/mysql/format_example.txt"),
    "sqlite":     load("agents/dashboard/dialects/sqlite/format_example.txt"),
    "oracledb":   load("agents/dashboard/dialects/oracle/format_example.txt"),
}
