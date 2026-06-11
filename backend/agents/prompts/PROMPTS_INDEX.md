# Dashboard Prompts Index

This directory contains the modular prompt files extracted from `dashboard_prompts.py`. Each file represents a distinct prompt used in the dashboard generation pipeline.

## File Organization

### Core System Prompts

1. **01_domain_detection_prompt.txt**
   - Purpose: Classifies database domain (sales, finance, hr, healthcare, etc.)
   - Used in: Call 1 (Domain Detection)
   - Output: Single lowercase domain keyword

2. **02_schema_structural_hint_prompt.txt**
   - Purpose: Executive analytics metric engineering protocol
   - Guides KPI discovery through 6 analysis patterns
   - Used in: Call 2 (Planner preparation)
   - Output: Strategic thinking guidelines

3. **03_dashboard_main_system_prompt.txt**
   - Purpose: Main dashboard generation prompt
   - Comprehensive rules for dashboard creation
   - Used in: Call 2 (Dashboard Planner)
   - Output: JSON dashboard configuration (no SQL)
   - Key sections:
     - Reasoning process
     - Output shape specification
     - 11 hard rules
     - KPI card rules
     - 9-tier KPI planning framework

4. **12_planner_system_prompt.txt**
   - Purpose: Dashboard planner - decides WHAT to visualize
   - Used in: Call 2 alternative (Component Planning)
   - Output: JSON component plan with intent descriptions
   - Key rules: P1-P10 for planning validation

5. **13_sql_writer_system_prompt.txt**
   - Purpose: SQL generation from component plans
   - Used in: Call 3 (SQL Writer)
   - Output: JSON object mapping component IDs to SQL queries
   - Includes 10 complex SQL patterns (A-J)

### Supporting Guidelines

6. **04_chart_selection_heuristic.txt**
   - Purpose: Decision framework for chart type selection
   - Covers 6 questions (Q1-Q6) for chart selection
   - Addresses: line_chart, bar_chart, donut_chart, scatter_chart, histogram, data_table

7. **05_component_type_specs.txt**
   - Purpose: Technical specifications for each component type
   - Details: SQL structure, key requirements, and time_column usage
   - Component types: bar_chart, data_table, donut_chart, histogram, line_chart, scatter_chart, kpi_card

8. **06_filter_metadata_and_size_guidance.txt**
   - Purpose: UI filter configuration and component sizing
   - Filter types: granularity, top_n, category, bins, search, none
   - Size guidance: small, medium, large

9. **07_anti_patterns_and_self_check.txt**
   - Purpose: Anti-patterns to avoid and validation checklist
   - 12 anti-patterns identified
   - 16-point self-check list

### Database Dialect Rules

10. **08_dialect_sql_rules_postgresql.txt**
    - PostgreSQL-specific SQL syntax rules

11. **09_dialect_sql_rules_mysql.txt**
    - MySQL-specific SQL syntax rules

12. **10_dialect_sql_rules_sqlite.txt**
    - SQLite-specific SQL syntax rules

13. **11_dialect_sql_rules_oracledb.txt**
    - Oracle-specific SQL syntax rules

## Design Principles

The original `dashboard_prompts.py` follows three core principles:

1. **GENERIC**: No business-vertical bias. Schema is the source of truth.
2. **STRICT**: No LIMIT/FETCH/TOP allowed. Backend strips defensively too.
3. **UNBIASED**: No chart type is privileged. Format examples rotate through all types.

## Prompt Flow

```
Input: Database schema + sample data
   ↓
Call 1 (Domain Detection) → 01_domain_detection_prompt.txt
   ↓ (domain keyword)
Call 2a (Schema Hint) → 02_schema_structural_hint_prompt.txt
   ↓
Call 2b (Dashboard Planning) → 03_dashboard_main_system_prompt.txt + 04_chart_selection_heuristic.txt + 05_component_type_specs.txt
   ↓ (dashboard JSON, no SQL)
Call 3 (SQL Writing) → 13_sql_writer_system_prompt.txt + dialect rules (08-11)
   ↓
Output: Complete dashboard config with SQL queries
```

## Using These Prompts

To use these prompts in your application:

1. Load the appropriate prompt file based on the pipeline stage
2. Append dialect-specific SQL rules (files 08-11)
3. Include relevant supporting guidelines (files 04-07)
4. Pass to the LLM for the corresponding pipeline call

## Related Files

- **Original file**: `dashboard_prompts.py` (consolidates all prompts in Python)
- **Configuration examples**: Dialect-specific JSON format examples (removed from individual files but referenced in 03 and 13)
- **Usage in agents**: Loaded by dashboard agent for three-call pipeline

## Notes

- These files maintain the exact text from the original Python file
- Numbered prefixes (01-13) indicate logical ordering and relationships
- All anti-patterns and rules are preserved for consistency
- Files are organized by purpose, not by pipeline stage number
