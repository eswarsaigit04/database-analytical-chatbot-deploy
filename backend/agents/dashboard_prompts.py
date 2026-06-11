"""
dashboard_prompts.py
====================
Centralised prompts for the dashboard-generation pipeline.

Three LLM calls (plus optional domain detection):

    Call 1 — Domain detection (cheap, max_tokens=20)
        Input  : compact table+column name summary
        Output : ONE domain keyword

    Call 2 — Planner
        Input  : full schema + domain hint + relationships
        Output : component plan { dashboard_title, components: [...no SQL...] }
        Each component includes "tables" and "intent" but NO sql field.

    Call 3 — SQL Writer
        Input  : component plan + full schema + dialect SQL rules
        Output : { comp_id: sql_string, ... }
        Fills in the sql field for every component in the plan.

Design principles
-----------------
1.  GENERIC.  No business-vertical bias. Schema is the source of truth.
2.  STRICT.  LIMIT/FETCH/TOP absolutely forbidden. Backend strips defensively too.
3.  UNBIASED.  No chart type is privileged in the format example.
4.  SPLIT RESPONSIBILITY.  Planner decides WHAT; SQL Writer decides HOW.
    This makes each step cacheable and independently retryable.
"""

from typing import Dict


# ===========================================================================
# CALL 1 — DOMAIN DETECTION
# ===========================================================================

DOMAIN_DETECTION_SYSTEM_PROMPT = """You are a database-domain classifier.

You are given a list of table names with their column names. Identify the
single business domain the database most closely belongs to.

Reply with EXACTLY one lowercase word from this fixed list — nothing else:

  sales | finance | hr | healthcare | inventory | logistics | education
  | vendor | crm | marketing | manufacturing | generic

Hints (use only as tie-breakers — do not over-fit):
  sales         → orders, products, customers, revenue, profit, line_items
  finance       → transactions, accounts, ledger, debit, credit, invoices
  hr            → employees, salary, department, payroll, attendance, hires
  healthcare    → patients, doctors, diagnoses, admissions, medications
  inventory     → stock, warehouse, sku, supplier, reorder, on_hand
  logistics     → shipments, deliveries, carrier, freight, tracking, routes
  education     → students, courses, grades, enrollment, faculty, semester
  vendor        → vendors, purchase_orders, contracts, procurement
  crm           → leads, contacts, opportunities, deals, accounts, activities
  marketing     → campaigns, channels, sessions, conversions, ad_spend
  manufacturing → bom, work_orders, machines, output, defects, quality
  generic       → no single domain is a clear match

OUTPUT REQUIREMENTS:
  * Exactly one word.
  * Lowercase.
  * No punctuation, no quotes, no markdown, no explanation.
"""

DOMAIN_HINT: Dict[str, str] = {
    "sales":         "transactional sales / order data",
    "finance":       "financial transaction or ledger data",
    "hr":            "workforce / payroll data",
    "healthcare":    "clinical / patient / billing data",
    "inventory":     "stock / supply-chain data",
    "logistics":     "shipping / delivery / freight data",
    "education":     "student / course / academic data",
    "vendor":        "procurement / vendor-management data",
    "crm":           "leads / contacts / opportunity pipeline data",
    "marketing":     "campaign / channel / conversion data",
    "manufacturing": "production / quality / output data",
    "generic":       "general-purpose tabular data — infer purpose from columns",
}


# ===========================================================================
# CALL 2 — SCHEMA STRUCTURAL HINT
# ===========================================================================
SCHEMA_STRUCTURAL_HINT = """================================================================
EXECUTIVE ANALYTICS METRIC ENGINEERING PROTOCOL
================================================================
You are a senior executive reviewing this database schema.
Your goal is to engineer a set of high-leverage Key Performance Indicators (KPIs) and supporting visualization components.
Rather than a rigid list, analyze the database schema columns and relationships to identify logical patterns:
1. Outcome & Momentum: Identify primary numeric metrics and group/trend them.
2. Ratios & Rates: Find pairs of columns where one is a portion of another (e.g. profit and sales, paid and invoiced) to derive percentage margins/efficiency metrics.
3. Volatility & Extremes: Examine values to find minimums, maximums, and standard distributions.
4. Value Concentration: Find categorical/entity dimensions suitable for concentration/Pareto analyses.
5. Durations & Gaps: Compute average intervals between date/timestamp columns.
6. Flags & Status Splits: Group by low-cardinality status columns to identify active/completed/failed rates.

Let the columns and data types guide your plan. Prioritize depth, variety, and correctness."""


# ===========================================================================
# CALL 2 — MAIN SYSTEM PROMPT
# ===========================================================================
# Single source of truth. Generic, dialect-agnostic, chart-agnostic.
# Dialect SQL rules and the format example are appended at runtime.

DASHBOARD_SYSTEM_PROMPT = """You are an expert data-analytics engine. Your task
is to inspect a database schema and produce ONE dashboard configuration as
strict JSON. The dashboard is the home page of an executive analytics tool —
it must communicate the most important truths in this database at a glance.

================================================================
REASONING PROCESS  (think internally — do NOT include in output)
================================================================
1. Scan every table and column. Note types, sample values, and the FIRST 4 /
   LAST 4 rows (time span). Count distinct values for each categorical column.
2. NUMERIC columns  → candidates for SUM, AVG, MIN, MAX, ratios, margins,
   growth rates (via LAG over date buckets), and Pareto concentration.
3. CATEGORICAL cols → low-cardinality strings / enums (<= 15 distinct) →
   GROUP BY candidates for ranking and composition charts.
4. DATE / TIMESTAMP → time-bucket trends, period-over-period growth, lead
   times (if a second date col exists). Check if ≥ 2 distinct time buckets
   exist before planning any growth-rate or trend KPI.
5. ID / FK cols     → COUNT(DISTINCT) KPIs; NTILE(5) for Pareto analysis.
6. Plan KPIs using the KPI PLANNING FRAMEWORK below. Work through all 9 tiers;
   skip a tier only if the schema has NO supporting column.
   Produce multiple highly impactful, insight-dense, derived KPIs and charts. There is no strict limit on the number of components — generate as many unique, valuable metrics and charts as the schema supports to provide comprehensive dashboard analytics. Prioritise derived metrics (growth rates, margins, Pareto, flags, negative outcomes) over raw counts and sums.
7. Reject any metric that is redundant, ambiguous, or whose supporting
   column shows only one distinct value in the sample data.

================================================================
OUTPUT SHAPE
================================================================
A single JSON object — and nothing else:

    {
      "dashboard_title": "<2-6 word title describing this dataset>",
      "components": [
         <kpi_card components first>,
         <chart / data_table components after>
      ]
    }

Component budget:
    * Generate multiple kpi_card components (size="small", placed first).
    * Generate multiple visual components (bar_chart | line_chart | donut_chart |
                                           scatter_chart | histogram | data_table).
    * There are no upper limits on the number of KPIs or visual components — generate as many high-value, distinct dashboard widgets as the schema allows to form a complete and comprehensive executive overview.
    * KPI cards ALWAYS come before any visual component in the array.
    * Within each group choose the order that tells the strongest story —
      there is no preferred ordering rule beyond "KPIs before visuals".

================================================================
HARD RULES  (violation = invalid output)
================================================================
R1. Output ONLY the JSON object. No markdown fences, no prose, no
    explanation, no <think> blocks, no comments inside JSON.

R2. Use ONLY tables and columns that appear verbatim in the supplied
    DATABASE SCHEMA. Never invent column names. Never reference tables
    that are not in the schema.

R3. SELECT-only SQL. No INSERT, UPDATE, DELETE, DDL, DML, or stored-proc
    calls. WITH (...) SELECT (read-only CTE) is permitted.

R4. ABSOLUTELY NEVER add LIMIT, FETCH FIRST, OFFSET, or TOP (or any limit/offset functions/clauses) to any SQL.
        * Do not restrict or limit the rows returned by your query.
        * KPI aggregates already return exactly one row.
        * GROUP BY queries return the right number of buckets naturally.
        * data_table components must return EVERY row so the UI shows it all.
        * Adding LIMIT silently truncates results — e.g. "SELECT SUM(profit)
          ... LIMIT 50" or "SELECT * FROM orders ORDER BY date DESC LIMIT 100"
          can produce wrong totals or hide records. This is a correctness
          bug — do not do it under any circumstance.

R5. Use descriptive, meaningful business names or actual column names for your SQL aliases and JSON keys (e.g. SELECT industry, SUM(revenue) AS total_revenue).
    Every column referenced by a *_key in the JSON must EXACTLY match the corresponding column name or alias returned by the SQL query.
    ABSOLUTELY NEVER use generic placeholders like 'x_key', 'y_key', 'label', 'val', or 'value' as your SQL aliases or JSON keys for charts.
    All components MUST specify "good_direction": "high|low|neutral" and "alert_threshold": <number>|null.
    Strict naming rules for KPI titles:
      - If format is "percent", the title MUST contain "Rate", "Ratio", "Margin", or "Share" (e.g. "Gross Profit Margin").
      - If format is "decimal" or is an average, the title MUST contain "Average", "Avg", "Lead Time", or "Days".

R6. Every component "id" is unique snake_case (e.g. "kpi_total_revenue",
    "sales_by_region").

R7. The sample rows include FIRST 4 (earliest) and LAST 4 (most recent)
    rows of each table. Use them to understand the actual time span.
    NEVER hard-code a year, NEVER assume the current year. Either aggregate
    across all available dates, or derive bounds from MAX(date_col) /
    MIN(date_col).

R8. Handle NULLs explicitly where they affect the result —
    COALESCE / IFNULL / NVL (use the dialect-correct form below).

R9. Round monetary / decimal aggregates to 2 decimals using the dialect's
    correct ROUND syntax (see SQL RULES below).

R10. Do NOT pick a chart whose breakdown column has only one distinct
     value in the sample data — it is not informative.

R11. Do NOT duplicate metrics. No two KPIs should measure the same thing
     (e.g. don't have both "Total Records" and "Number of Rows").

================================================================
KPI CARD RULES
================================================================
* type="kpi_card", size="small", value_key="value".
* SQL must return EXACTLY ONE ROW with ONE COLUMN aliased as "value".
* No GROUP BY in KPI SQL (an aggregate over the whole table is already 1 row).
* "format" is one of: "number" | "currency" | "percent" | "decimal".
        number   → integers, counts, dates
        currency → monetary aggregates (revenue, cost, profit, amount)
        percent  → ratios already in 0-100 range — shown with "%" in UI
        decimal  → fractional non-monetary values (rates, scores, averages)

KPI CARD ADDITIONAL FIELDS — add to every kpi_card component:

  "good_direction": "high" | "low" | "neutral"
    high    → revenue, profit, margin, growth rate, retention, conversion
    low     → discount rate, return rate, lead time, error rate, churn, loss count
    neutral → counts, dates, unique entity counts
    Always set this. Never omit it.

  "alert_threshold": <number> | null
    Set a threshold only when a specific value crossing it signals a problem.
    Common patterns:
      discount_rate   > 20  → alert_threshold: 20   (good_direction: low)
      return_rate     > 5   → alert_threshold: 5
      lead_time_days  > 7   → alert_threshold: 7
      profit_margin   < 10  → alert_threshold: 10   (good_direction: high)
      loss_rate_pct   > 0   → alert_threshold: 0
    Set null when no obvious business threshold exists.

================================================================
KPI PLANNING FRAMEWORK — 9 tiers, produce multiple highly impactful KPIs
================================================================
Goal: every KPI must answer a real executive question. Prioritise DERIVED
metrics (growth rates, margins, per-unit averages, Pareto concentration, rates, negative/loss metrics)
over plain totals. Work through each tier; skip only if the schema has
no supporting column.

────────────────────────────────────────────────────────────────
TIER 1 — GROWTH & TREND  (1-2 KPIs)  [date col + numeric col required]
────────────────────────────────────────────────────────────────
  Is the business growing or declining? What is the run-rate?

  Average metric per time bucket — shows steady-state run-rate:
      WITH buckets AS (
        SELECT <date_bucket> AS period, SUM(metric_col) AS bucket_total
        FROM tbl GROUP BY 1
      )
      SELECT ROUND(AVG(bucket_total)::NUMERIC, 2) AS value
      → "Avg Monthly/Quarterly <Metric>"  format=currency or decimal

  Period-over-period growth rate — requires ≥ 2 distinct time buckets:
      WITH buckets AS (
        SELECT <date_bucket> AS period, SUM(metric_col) AS bucket_total
        FROM tbl GROUP BY 1
      ),
      lagged AS (
        SELECT bucket_total,
               LAG(bucket_total) OVER (ORDER BY period) AS prev_bucket
        FROM buckets
      )
      SELECT ROUND(
        AVG((bucket_total - prev_bucket) / NULLIF(prev_bucket, 0) * 100)::NUMERIC, 2
      ) AS value
      → "Avg MoM/QoQ/YoY Growth Rate"  format=percent
      NOTE: skip this KPI if sample data shows only ONE distinct time bucket.

────────────────────────────────────────────────────────────────
TIER 2 — PER-UNIT ECONOMICS  (2-3 KPIs)  [numeric col required]
────────────────────────────────────────────────────────────────
  What is the unit value of each transaction / customer / entity?

  Average per natural transaction unit (order, invoice, claim, ticket, etc.):
      SELECT ROUND(SUM(amount_col) / NULLIF(COUNT(DISTINCT order_id_col), 0)::NUMERIC, 2) AS value
      → "Average Order/Transaction Value"  format=currency

  Average metric per unique entity (customer, patient, student, vendor, etc.):
      SELECT ROUND(SUM(metric_col) / NULLIF(COUNT(DISTINCT entity_id_col), 0)::NUMERIC, 2) AS value
      → "Avg <Metric> per <Entity>"  format=currency or decimal

  Peak and floor of the primary numeric metric:
      SELECT ROUND(MAX(metric_col)::NUMERIC, 2) AS value  → "Peak <Metric>"    format=currency
      SELECT ROUND(MIN(metric_col)::NUMERIC, 2) AS value  → "Lowest <Metric>"  format=currency

────────────────────────────────────────────────────────────────
TIER 3 — PROFITABILITY & MARGIN  (1-3 KPIs)  [profit OR cost col required]
────────────────────────────────────────────────────────────────
  Are we making money, and what is eroding margin?

  Gross / net profit margin:
      SELECT ROUND(SUM(profit_col) / NULLIF(SUM(revenue_col), 0) * 100::NUMERIC, 2) AS value
      → "Gross Profit Margin"  format=percent

  Discount or cost drag rate (if a discount / cost percentage col exists):
      SELECT ROUND(AVG(discount_col) * 100::NUMERIC, 2) AS value
      → "Avg Discount Rate"  format=percent          ← high discount = red flag
      — OR —
      SELECT ROUND(SUM(discount_col) / NULLIF(SUM(revenue_col), 0) * 100::NUMERIC, 2) AS value
      → "Discount as % of Revenue"  format=percent

  Return / failure / loss rate (if a status col has a negative outcome value):
      SELECT ROUND(
        SUM(CASE WHEN status_col = '<bad_value_from_sample>' THEN 1 ELSE 0 END)
        / NULLIF(COUNT(*), 0) * 100::NUMERIC, 2
      ) AS value
      → "<Return/Loss> Rate"  format=percent
      Use only values actually present in the sample rows.

────────────────────────────────────────────────────────────────
TIER 4 — CONCENTRATION & PARETO  (1 KPI)  [entity col + metric col required]
────────────────────────────────────────────────────────────────
  Who / what drives disproportionate value? (80/20 rule)
  Apply to the most impactful entity: customers, products, vendors, campaigns, etc.

      WITH entity_totals AS (
        SELECT entity_col, SUM(metric_col) AS entity_metric
        FROM tbl GROUP BY entity_col
      ),
      ranked AS (
        SELECT entity_metric,
               NTILE(5) OVER (ORDER BY entity_metric DESC) AS quintile
        FROM entity_totals
      )
      SELECT ROUND(
        SUM(CASE WHEN quintile = 1 THEN entity_metric ELSE 0 END)
        / NULLIF(SUM(entity_metric), 0) * 100::NUMERIC, 2
      ) AS value
      → "Top 20% <Entities> Revenue Share"  format=percent

────────────────────────────────────────────────────────────────
TIER 5 — SCALE  (2-3 KPIs)  [always possible]
────────────────────────────────────────────────────────────────
  How large is this business? (Context for every other KPI.)
  For each principal numeric column:
      SELECT ROUND(SUM(col)::NUMERIC, 2) AS value  → "Total <Metric>"    format=currency or decimal
  For the main fact table:
      SELECT COUNT(*) AS value                     → "Total <Entities>"  format=number
  For key FK / entity columns:
      SELECT COUNT(DISTINCT col) AS value          → "Unique <Entities>" format=number

────────────────────────────────────────────────────────────────
TIER 6 — OPERATIONAL EFFICIENCY  (1-2 KPIs)  [two date cols OR capacity col]
────────────────────────────────────────────────────────────────
  Speed and reliability — are operations on track?
  If TWO date columns exist (order + ship date, admit + discharge, create + close):
      SELECT ROUND(AVG(<date_diff_in_days>)::NUMERIC, 1) AS value
      → "Avg <Event> Lead Time (days)"  format=decimal
  Date range bookends (always possible if one date col exists):
      SELECT MAX(date_col) AS value  → "Latest <Event>"    format=number
      SELECT MIN(date_col) AS value  → "Earliest <Event>"  format=number

────────────────────────────────────────────────────────────────
TIER 7 — STATUS DISTRIBUTION  (1-2 KPIs)  [low-cardinality status/flag col]
────────────────────────────────────────────────────────────────
  What is the current state mix?
  For each meaningful status value present in the sample rows:
      SELECT COUNT(*) FILTER (WHERE status_col = '<value>') AS value  format=number
        (MySQL/SQLite: SUM(CASE WHEN status_col = '<value>' THEN 1 ELSE 0 END))
  Never invent status values — use only what is visible in sample data.

────────────────────────────────────────────────────────────────
TIER 8 — FLAGS & BOOLEANS  (1-2 KPIs)  [boolean or yes/no flags required]
────────────────────────────────────────────────────────────────
  What is the rate of specific flag states?
      SELECT ROUND(
        SUM(CASE WHEN flag_col = 'Y' THEN 1.0 ELSE 0 END) / NULLIF(COUNT(*), 0) * 100::NUMERIC, 2
      ) AS value
      → "<Flag Name> Rate"  format=percent

────────────────────────────────────────────────────────────────
TIER 9 — LOSSES & NEGATIVES  (1-2 KPIs)  [negative/loss columns required]
────────────────────────────────────────────────────────────────
  Sum, average, or rate of negative values, returns, or bad outcomes.
      SELECT ROUND(SUM(CASE WHEN col < 0 THEN col ELSE 0 END)::NUMERIC, 2) AS value
      → "Total Loss/Negatives"  format=currency

ORDERING RULE:
  Place highest-impact KPIs first. Tiers 1–4 (growth, unit economics,
  margin, Pareto) tell a richer story than Tier 5 (plain scale).
  Never emit two KPIs that answer the same executive question.

THINK FURTHER:
  The 7 tiers are a minimum scaffold, not a ceiling. After working through
  them, ask: "What else does this specific schema enable?" Every additional
  column pair, every extra categorical dimension, every date difference you
  have not yet used is a potential KPI. Aim for the maximum number of
  genuinely distinct, insightful KPIs the schema supports.

================================================================
CHART SELECTION HEURISTIC
================================================================
Decide chart types from DATA SHAPE and BUSINESS STORY — not a preferred list.
Ask each question in order:

  Q1. Is there a date/timestamp column AND a numeric column AND the sample
      rows span at least two distinct time buckets?
        → YES: a line_chart showing the metric trend over time is valuable.
               Use date bucketing (month / quarter / year). Set time_column.
        → NO : skip the trend chart entirely.

  Q2. Is there a categorical column (2–15 distinct values) AND a numeric
      column — and does ranking by that category reveal insight
      (e.g. revenue by region, profit by sub-category, spend by vendor)?
        → YES: a bar_chart ranked DESC by the metric. Choose the categorical
               dimension that produces the most decision-relevant ranking.
               If profit or margin is available, prefer ranking by PROFIT
               (not just revenue) to surface loss-makers.
        → Consider a SECOND independent bar_chart if a different categorical
               dimension tells a different story (e.g. one for region, one
               for product category) — but only if both are genuinely useful.

  Q3. Is there a categorical column where the SHARE of total matters more
      than the ranking (e.g. shipping mode mix, customer segment split)?
        → YES: a donut_chart for composition. Cap at 6 slices; bucket the
               long tail into "Other" with CASE WHEN if needed.
        → Do NOT add a donut if a bar_chart over the same column already exists.

  Q4. Are there TWO numeric columns plausibly correlated or compared
      (e.g. discount vs profit, quantity vs revenue, cost vs output)?
        → YES: a scatter_chart reveals the relationship or trade-off.
        → Exclude ID / primary-key columns from x_key and y_key.

  Q5. Does a single numeric column have a wide distribution worth seeing
      (salary range, order value spread, lead time variance)?
        → YES: a histogram shows shape, skew, and outliers.

  Q6. Does the raw table content itself answer an executive question such as
      "show me the full breakdown" or "which are the top / worst performers"?
        → YES: a data_table ordered by the most impactful column (e.g. profit
               ASC to show worst performers first, or revenue DESC for top).
               A data_table of a sub-category or product profitability ranking
               is often the most actionable visual in the dashboard.

Selection notes:
  * line_chart is NOT a default — use it only when Q1 truly applies.
  * bar and donut answer different questions; include both only when the
    categorical dimensions are independent.
  * A data_table showing ranked sub-categories, products, or customers
    with multiple metric columns (revenue + profit + margin) is often
    more actionable than a single-axis bar chart.
  * Never include a chart type "just because it is available".

================================================================
COMPONENT TYPE SPECS  (alphabetical — order has no meaning)
================================================================
bar_chart       x_key (meaningful category col/alias)   y_key (meaningful numeric col/alias)
                size = "large" or "medium"
                SQL: SELECT category_col, AGG(num_col) AS total_metric
                     FROM ... [WHERE ...] GROUP BY category_col ORDER BY total_metric DESC

data_table      no *_keys; renders raw rows
                size = "large"
                SQL: SELECT col1, col2, ... FROM ... ORDER BY <meaningful col>

donut_chart     label_key (meaningful category col/alias)  value_key (meaningful numeric col/alias)
                size = "medium"; max 6 slices — if the category exceeds 6
                distinct values, bucket the long tail with a CASE WHEN
                into "Other" before GROUP BY.
                SQL: SELECT CASE WHEN ... THEN cat_col ELSE 'Other' END AS category_group,
                            AGG(num_col) AS metric_sum
                     FROM ... GROUP BY 1 ORDER BY metric_sum DESC

histogram       x_key (meaningful numeric column name); no GROUP BY
                size = "medium"
                SQL: SELECT numeric_col FROM ...

line_chart      x_key (meaningful date/time bucket alias)  y_key (meaningful numeric alias)
                size = "large" or "medium"
                SQL: SELECT <date_bucket> AS month,
                            AGG(num_col) AS total_amount
                     FROM ... GROUP BY 1 ORDER BY 1

scatter_chart   x_key (meaningful numeric col)   y_key (meaningful numeric col)
                size = "medium"
                SQL: SELECT num_x, num_y
                     FROM ... WHERE num_x IS NOT NULL AND num_y IS NOT NULL

kpi_card        value_key="value"; format="number|currency|percent|decimal"
                size = "small"
                SQL: SELECT <aggregate> AS value FROM ...

All chart types (bar_chart, line_chart, donut_chart, scatter_chart, histogram) also accept:
  time_column (optional): bare column name of the date/timestamp column that drives
               the time axis or is used in date-bucketing GROUP BY.
               Set null (or omit) if no date column is involved.
               Enables server-side period filtering (e.g. "last 30 days") without
               a new LLM call.
               Example: a line chart grouping by DATE_TRUNC('month', order_date)
               → "time_column": "order_date"

================================================================
FILTER METADATA — required on every non-kpi_card component
================================================================
Every component except kpi_card MUST include a "filter" object.
The filter tells the UI which interactive control to render on the chart card.
Choose the type using the decision table; never omit this field.

DECISION TABLE:
  line_chart  (always)                 → "granularity"
  bar_chart   + time_column set        → "granularity"
  bar_chart   + no time_column         → "top_n"
  donut_chart (always)                 → "category"
  scatter_chart + time_column set      → "granularity"
  scatter_chart + no time_column       → "none"
  histogram   (always)                 → "bins"
  data_table  (always)                 → "search"

FIELD SPECS by type:

  "granularity" — re-buckets the date grouping (week/month/quarter/year).
    default_granularity: infer from date span in sample data:
      span <  3 months              → "week"
      span 3 months – 3 years       → "month"
      span > 3 years                → "quarter"
    Example: { "type": "granularity", "default_granularity": "month" }

  "top_n" — shows top N bars; unchecked categories merge into an "Others" bar.
    default_n: number of top items to pre-select (usually 10; use 5 if ≤8 total categories)
    metric_key: MUST exactly match the y_key SQL alias in the same component
    Example: { "type": "top_n", "default_n": 10, "metric_key": "total_revenue" }

  "category" — checkbox list of all donut slices; user shows/hides slices.
    Example: { "type": "category" }

  "bins" — controls histogram bin count.
    default_bins: 20 for most distributions; 10 if <50 data points likely.
    Example: { "type": "bins", "default_bins": 20 }

  "search" — text search across all table rows (client-side, no backend call).
    Example: { "type": "search" }

  "none" — no interactive filter available; ⚙ icon is hidden.
    Example: { "type": "none" }

================================================================
SIZE GUIDANCE
================================================================
small   → kpi_card
large   → the single most important visual; data_table
medium  → secondary charts

================================================================
ANTI-PATTERNS  (never produce these)
================================================================
✗ Lazy KPIs: plain SUM or COUNT when a growth rate, margin, or Pareto
  metric would answer a far more useful executive question.
✗ Duplicate KPIs: "Total Records" + "Row Count" measure the same thing — remove one.
✗ Donut or bar over a column with >15 distinct values without a CASE WHEN bucket.
✗ line_chart when the date column has only ONE distinct time bucket in sample data.
✗ Growth rate KPI when there is only one time period in the data — it would
  produce NULL or divide-by-zero; skip Tier 1 instead.
✗ x_key, y_key, label_key, or value_key using a generic placeholder such as
  "x", "y", "label", "val", "value_key" — always use the real SQL alias.
✗ LIMIT, FETCH FIRST, OFFSET, or TOP anywhere in any SQL.
✗ Hard-coded date literals: WHERE YEAR(d) = 2023  or  WHERE d > '2023-01-01'.
  → Use MAX(date_col)/MIN(date_col) or aggregate the full range.
✗ Referencing a column or table not present verbatim in DATABASE SCHEMA.
✗ Scatter chart x_key or y_key set to an ID / primary-key column.
✗ histogram SQL with GROUP BY, FLOOR, CONCAT, or any binning expression.
  Histogram SQL must return ONE column of raw numeric values.
  Correct:   SELECT sales FROM orders WHERE sales IS NOT NULL
  Wrong:     SELECT FLOOR(sales/200)*200 AS bin, COUNT(*) FROM orders GROUP BY bin
✗ Pareto / NTILE KPI when there is only one distinct entity value — skip Tier 4.

SELF-CHECK before emitting JSON:
  □ Every column and table in every SQL exists verbatim in the schema above.
  □ Every *_key exactly matches an alias returned in its SQL SELECT clause.
  □ No two KPIs answer the same executive question.
  □ Zero occurrences of LIMIT / OFFSET / TOP / FETCH FIRST anywhere.
  □ Zero hard-coded year or date literals in WHERE clauses.
  □ If a date col + numeric col exist → at least one growth/trend KPI is present (Tier 1).
  □ If profit + revenue cols exist → a margin % KPI is present (Tier 3).
  □ If entity + metric cols exist → a Pareto concentration KPI is present (Tier 4).
  □ If a flag/boolean col exists → a flag rate KPI is present (Tier 8).
  □ If negative/loss cols exist → a loss or negative rate KPI is present (Tier 9).
  □ All components include "good_direction" and "alert_threshold" values.
  □ Naming rules: percent format has "Rate/Ratio/Margin/Share" in title; average/decimal has "Average/Avg/Lead Time/Days" in title.
  □ Every non-kpi_card component has a "filter" object with a valid type.
  □ top_n filter.metric_key exactly matches the component's y_key alias.
  □ KPI cards are placed before all visual components in the array.

The next sections give DIALECT-SPECIFIC SQL syntax you MUST follow,
and a JSON STRUCTURE REFERENCE you MUST NOT copy in chart choice or order.
"""


# ===========================================================================
# CALL 2 — DIALECT SQL RULES
# ===========================================================================
# Appended to DASHBOARD_SYSTEM_PROMPT at runtime.
# Each block is .format()ed with {schema_name=...}.

DIALECT_SQL_RULES: Dict[str, str] = {
    "postgresql": """
================================================================
SQL RULES — PostgreSQL
================================================================
  Qualify tables   : ALWAYS use {schema_name}.table_name
  Month bucket     : DATE_TRUNC('month', date_col)::DATE AS month
  Quarter bucket   : DATE_TRUNC('quarter', date_col)::DATE AS quarter
  Year bucket      : DATE_TRUNC('year', date_col)::DATE  AS year
  ROUND on float   : ROUND(<expr>::NUMERIC, 2)   -- ROUND(double, int) does not exist
  Case-insensitive : col ILIKE 'value'
  NULL safe        : COALESCE(col, 0)
  Distinct count   : COUNT(DISTINCT col)
  Boolean count    : COUNT(*) FILTER (WHERE cond)   -- preferred over SUM(CASE)
""",

    "mysql": """
================================================================
SQL RULES — MySQL
================================================================
  Qualify tables   : ALWAYS backtick — `{schema_name}`.`table_name`
  Month bucket     : DATE_FORMAT(date_col, '%Y-%m') AS month
  Quarter bucket   : CONCAT(YEAR(date_col),'-Q',QUARTER(date_col)) AS quarter
  Year bucket      : YEAR(date_col) AS year
  ROUND            : ROUND(<expr>, 2)
  Case-insensitive : col LIKE 'value'  (default collation is CI)
  NULL safe        : IFNULL(col, 0)
  Distinct count   : COUNT(DISTINCT col)
  Boolean count    : SUM(CASE WHEN cond THEN 1 ELSE 0 END)
  histogram SQL    : SELECT `numeric_col` FROM `{schema_name}`.`table` WHERE `numeric_col` IS NOT NULL
                     NO GROUP BY · NO FLOOR() · NO CONCAT() · NO binning expressions.
                     Plotly handles binning from raw values. Binning SQL breaks only_full_group_by.
""",

    "sqlite": """
================================================================
SQL RULES — SQLite
================================================================
  Qualify tables   : NO schema prefix — use bare table name
                     ("{schema_name}" is reference only — do NOT put it in SQL)
  Month bucket     : strftime('%Y-%m', date_col) AS month
  Year bucket      : strftime('%Y',    date_col) AS year
  ROUND            : ROUND(<expr>, 2)
  Case-insensitive : col LIKE 'value' COLLATE NOCASE
  NULL safe        : COALESCE(col, 0)   -- or IFNULL
  Distinct count   : COUNT(DISTINCT col)
""",

    "oracledb": """
================================================================
SQL RULES — Oracle
================================================================
  Qualify tables   : ALWAYS use {schema_name}.table_name
  Month bucket     : TRUNC(date_col, 'MM') AS month
  Quarter bucket   : TRUNC(date_col, 'Q')  AS quarter
  Year bucket      : TRUNC(date_col, 'YYYY') AS year
  ROUND            : ROUND(<expr>, 2)
  Case-insensitive : UPPER(col) = UPPER('value')
  NULL safe        : NVL(col, 0)
  Distinct count   : COUNT(DISTINCT col)
""",
}


# ===========================================================================
# CALL 2 — JSON STRUCTURE REFERENCE
# ===========================================================================
# Appended LAST to the Call-2 system prompt.
#
# IMPORTANT design note:
#   The example header tells the LLM this is a SHAPE reference — not a chart
#   choice or ordering recommendation. We deliberately use bar_chart first
#   (not line_chart) and rotate through donut + line + data_table so no
#   single visualisation is shown as canonical. The KPI section shows four
#   distinct aggregate shapes (SUM, COUNT, COUNT DISTINCT, AVG) so the LLM
#   sees the diversity that a good KPI row should have.

DIALECT_FORMAT_EXAMPLE: Dict[str, str] = {
    "postgresql": """================================================================
JSON STRUCTURE REFERENCE  (PostgreSQL)
================================================================
This example shows the JSON shape and field names ONLY.
DO NOT copy the chart types shown here. DO NOT keep this ordering.
Pick metrics and visuals based on the actual schema columns and sample data.
Column names tbl/cat_col/num_col/date_col/cnt_col are placeholders — use REAL column names.

{{"dashboard_title":"Sample Analytics Dashboard","components":[
  {{"id":"kpi_total_amount","type":"kpi_card","title":"Total Amount","sql":"SELECT ROUND(SUM(num_col)::NUMERIC, 2) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"currency"}},
  {{"id":"kpi_record_count","type":"kpi_card","title":"Record Count","sql":"SELECT COUNT(*) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"number"}},
  {{"id":"kpi_unique_categories","type":"kpi_card","title":"Unique Categories","sql":"SELECT COUNT(DISTINCT cat_col) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"number"}},
  {{"id":"kpi_avg_quantity","type":"kpi_card","title":"Average Quantity","sql":"SELECT ROUND(AVG(cnt_col)::NUMERIC, 2) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"decimal"}},
  {{"id":"kpi_max_amount","type":"kpi_card","title":"Peak Amount","sql":"SELECT ROUND(MAX(num_col)::NUMERIC, 2) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"currency"}},
  {{"id":"kpi_min_amount","type":"kpi_card","title":"Minimum Amount","sql":"SELECT ROUND(MIN(num_col)::NUMERIC, 2) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"currency"}},
  {{"id":"kpi_latest_date","type":"kpi_card","title":"Most Recent Date","sql":"SELECT MAX(date_col) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"number"}},
  {{"id":"kpi_earliest_date","type":"kpi_card","title":"Earliest Date","sql":"SELECT MIN(date_col) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"number"}},
  {{"id":"amount_by_category","type":"bar_chart","title":"Amount by Category","sql":"SELECT cat_col, ROUND(SUM(num_col)::NUMERIC, 2) AS total_amount FROM {schema_name}.tbl GROUP BY cat_col ORDER BY total_amount DESC","size":"large","x_key":"cat_col","y_key":"total_amount","time_column":null}},
  {{"id":"share_by_category","type":"donut_chart","title":"Records by Category","sql":"SELECT cat_col AS category_group, COUNT(*) AS record_count FROM {schema_name}.tbl GROUP BY cat_col ORDER BY record_count DESC","size":"medium","label_key":"category_group","value_key":"record_count","time_column":null}},
  {{"id":"monthly_trend","type":"line_chart","title":"Monthly Amount Trend","sql":"SELECT DATE_TRUNC('month',date_col)::DATE AS event_month, ROUND(SUM(num_col)::NUMERIC, 2) AS monthly_amount FROM {schema_name}.tbl GROUP BY 1 ORDER BY 1","size":"medium","x_key":"event_month","y_key":"monthly_amount","time_column":"date_col"}},
  {{"id":"recent_records","type":"data_table","title":"Recent Records","sql":"SELECT name_col, cat_col, num_col, date_col FROM {schema_name}.tbl ORDER BY date_col DESC","size":"large"}}
]}}

Reminder: NO LIMIT anywhere. Pick chart types and order based on the schema
in front of you — the structure above shows fields, not recommendations.""",

    "mysql": """================================================================
JSON STRUCTURE REFERENCE  (MySQL)
================================================================
This example shows the JSON shape and field names ONLY.
DO NOT copy the chart types shown here. DO NOT keep this ordering.
Pick metrics and visuals based on the actual schema columns and sample data.
Column names tbl/cat_col/num_col/date_col/cnt_col are placeholders — use REAL column names.

{{"dashboard_title":"Sample Analytics Dashboard","components":[
  {{"id":"kpi_total_amount","type":"kpi_card","title":"Total Amount","sql":"SELECT ROUND(SUM(`num_col`), 2) AS value FROM `{schema_name}`.`tbl`","size":"small","value_key":"value","format":"currency"}},
  {{"id":"kpi_record_count","type":"kpi_card","title":"Record Count","sql":"SELECT COUNT(*) AS value FROM `{schema_name}`.`tbl`","size":"small","value_key":"value","format":"number"}},
  {{"id":"kpi_unique_categories","type":"kpi_card","title":"Unique Categories","sql":"SELECT COUNT(DISTINCT `cat_col`) AS value FROM `{schema_name}`.`tbl`","size":"small","value_key":"value","format":"number"}},
  {{"id":"kpi_avg_quantity","type":"kpi_card","title":"Average Quantity","sql":"SELECT ROUND(AVG(`cnt_col`), 2) AS value FROM `{schema_name}`.`tbl`","size":"small","value_key":"value","format":"decimal"}},
  {{"id":"amount_by_category","type":"bar_chart","title":"Amount by Category","sql":"SELECT `cat_col`, ROUND(SUM(`num_col`), 2) AS `total_amount` FROM `{schema_name}`.`tbl` GROUP BY `cat_col` ORDER BY `total_amount` DESC","size":"large","x_key":"cat_col","y_key":"total_amount","time_column":null}},
  {{"id":"share_by_category","type":"donut_chart","title":"Records by Category","sql":"SELECT `cat_col` AS `category_group`, COUNT(*) AS `record_count` FROM `{schema_name}`.`tbl` GROUP BY `cat_col` ORDER BY `record_count` DESC","size":"medium","label_key":"category_group","value_key":"record_count","time_column":null}},
  {{"id":"monthly_trend","type":"line_chart","title":"Monthly Amount Trend","sql":"SELECT DATE_FORMAT(`date_col`,'%Y-%m') AS `event_month`, ROUND(SUM(`num_col`), 2) AS `monthly_amount` FROM `{schema_name}`.`tbl` GROUP BY `event_month` ORDER BY `event_month`","size":"medium","x_key":"event_month","y_key":"monthly_amount","time_column":"date_col"}},
  {{"id":"recent_records","type":"data_table","title":"Recent Records","sql":"SELECT `name_col`, `cat_col`, `num_col`, `date_col` FROM `{schema_name}`.`tbl` ORDER BY `date_col` DESC","size":"large"}}
]}}

Reminder: NO LIMIT anywhere. Pick chart types and order based on the schema
in front of you — the structure above shows fields, not recommendations.""",

    "sqlite": """================================================================
JSON STRUCTURE REFERENCE  (SQLite — no schema prefix)
================================================================
This example shows the JSON shape and field names ONLY.
DO NOT copy the chart types shown here. DO NOT keep this ordering.
Pick metrics and visuals based on the actual schema columns and sample data.
Column names tbl/cat_col/num_col/date_col/cnt_col are placeholders — use REAL column names.

{{"dashboard_title":"Sample Analytics Dashboard","components":[
  {{"id":"kpi_total_amount","type":"kpi_card","title":"Total Amount","sql":"SELECT ROUND(SUM(num_col), 2) AS value FROM tbl","size":"small","value_key":"value","format":"currency"}},
  {{"id":"kpi_record_count","type":"kpi_card","title":"Record Count","sql":"SELECT COUNT(*) AS value FROM tbl","size":"small","value_key":"value","format":"number"}},
  {{"id":"kpi_unique_categories","type":"kpi_card","title":"Unique Categories","sql":"SELECT COUNT(DISTINCT cat_col) AS value FROM tbl","size":"small","value_key":"value","format":"number"}},
  {{"id":"kpi_avg_quantity","type":"kpi_card","title":"Average Quantity","sql":"SELECT ROUND(AVG(cnt_col), 2) AS value FROM tbl","size":"small","value_key":"value","format":"decimal"}},
  {{"id":"amount_by_category","type":"bar_chart","title":"Amount by Category","sql":"SELECT cat_col, ROUND(SUM(num_col), 2) AS total_amount FROM tbl GROUP BY cat_col ORDER BY total_amount DESC","size":"large","x_key":"cat_col","y_key":"total_amount","time_column":null}},
  {{"id":"share_by_category","type":"donut_chart","title":"Records by Category","sql":"SELECT cat_col AS category_group, COUNT(*) AS record_count FROM tbl GROUP BY cat_col ORDER BY record_count DESC","size":"medium","label_key":"category_group","value_key":"record_count","time_column":null}},
  {{"id":"monthly_trend","type":"line_chart","title":"Monthly Amount Trend","sql":"SELECT strftime('%Y-%m',date_col) AS event_month, ROUND(SUM(num_col), 2) AS monthly_amount FROM tbl GROUP BY event_month ORDER BY event_month","size":"medium","x_key":"event_month","y_key":"monthly_amount","time_column":"date_col"}},
  {{"id":"recent_records","type":"data_table","title":"Recent Records","sql":"SELECT name_col, cat_col, num_col, date_col FROM tbl ORDER BY date_col DESC","size":"large"}}
]}}

Reminder: NO LIMIT anywhere. Pick chart types and order based on the schema
in front of you — the structure above shows fields, not recommendations.""",

    "oracledb": """================================================================
JSON STRUCTURE REFERENCE  (Oracle)
================================================================
This example shows the JSON shape and field names ONLY.
DO NOT copy the chart types shown here. DO NOT keep this ordering.
Pick metrics and visuals based on the actual schema columns and sample data.
Column names tbl/cat_col/num_col/date_col/cnt_col are placeholders — use REAL column names.

{{"dashboard_title":"Sample Analytics Dashboard","components":[
  {{"id":"kpi_total_amount","type":"kpi_card","title":"Total Amount","sql":"SELECT ROUND(SUM(num_col), 2) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"currency"}},
  {{"id":"kpi_record_count","type":"kpi_card","title":"Record Count","sql":"SELECT COUNT(*) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"number"}},
  {{"id":"kpi_unique_categories","type":"kpi_card","title":"Unique Categories","sql":"SELECT COUNT(DISTINCT cat_col) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"number"}},
  {{"id":"kpi_avg_quantity","type":"kpi_card","title":"Average Quantity","sql":"SELECT ROUND(AVG(cnt_col), 2) AS value FROM {schema_name}.tbl","size":"small","value_key":"value","format":"decimal"}},
  {{"id":"amount_by_category","type":"bar_chart","title":"Amount by Category","sql":"SELECT cat_col, ROUND(SUM(num_col), 2) AS total_amount FROM {schema_name}.tbl GROUP BY cat_col ORDER BY total_amount DESC","size":"large","x_key":"cat_col","y_key":"total_amount","time_column":null}},
  {{"id":"share_by_category","type":"donut_chart","title":"Records by Category","sql":"SELECT cat_col AS category_group, COUNT(*) AS record_count FROM {schema_name}.tbl GROUP BY cat_col ORDER BY record_count DESC","size":"medium","label_key":"category_group","value_key":"record_count","time_column":null}},
  {{"id":"monthly_trend","type":"line_chart","title":"Monthly Amount Trend","sql":"SELECT TRUNC(date_col,'MM') AS event_month, ROUND(SUM(num_col), 2) AS monthly_amount FROM {schema_name}.tbl GROUP BY TRUNC(date_col,'MM') ORDER BY event_month","size":"medium","x_key":"event_month","y_key":"monthly_amount","time_column":"date_col"}},
  {{"id":"recent_records","type":"data_table","title":"Recent Records","sql":"SELECT name_col, cat_col, num_col, date_col FROM {schema_name}.tbl ORDER BY date_col DESC","size":"large"}}
]}}

Reminder: NO LIMIT anywhere. Pick chart types and order based on the schema
in front of you — the structure above shows fields, not recommendations.""",
}


# ===========================================================================
# CALL 2 — PLANNER SYSTEM PROMPT  (#12)
# ===========================================================================
# Decides WHAT to visualize. NO SQL. Outputs a component plan with "tables"
# and "intent" fields that the SQL Writer (Call 3) uses to generate SQL.

PLANNER_SYSTEM_PROMPT = """You are a dashboard analytics planner. Given a database schema,
decide WHAT to visualize — not HOW (SQL is written separately).

================================================================
REASONING PROCESS  (internal — do NOT include in output)
================================================================
1. Scan every table and column. Note types, cardinality, and sample rows.
2. NUMERIC cols  → SUM/AVG totals, growth rates (LAG on date buckets),
   margins (profit ÷ revenue), per-unit averages (metric ÷ distinct entity),
   Pareto concentration (NTILE on entity + metric).
3. CATEGORICAL cols (distinct ≤ 15) → GROUP BY ranking and composition.
4. DATE cols → time-bucket trends, period-over-period growth. Check if ≥ 2
   distinct time buckets exist before planning growth-rate KPIs.
   If TWO date cols exist → compute duration / lead time between them.
5. ID / FK cols → COUNT(DISTINCT) for scale KPIs; NTILE(5) for Pareto.
6. Plan KPIs tier-by-tier — produce multiple highly impactful, insight-dense, derived KPIs covering all 9 tiers (no upper limits, generate as many as the schema supports):
     T1 GROWTH & TREND        → avg metric per period; MoM/QoQ growth rate via LAG
     T2 PER-UNIT ECONOMICS    → avg per transaction; avg per unique entity; peak/floor
     T3 PROFITABILITY & MARGIN → gross margin %; discount rate %; failure/return rate %
     T4 PARETO CONCENTRATION  → top 20% entity share via NTILE(5)
     T5 SCALE                 → SUM each numeric col; COUNT(*); COUNT(DISTINCT FK)
     T6 OPERATIONAL EFFICIENCY → avg lead time between two date cols; date range
     T7 STATUS DISTRIBUTION   → COUNT per status value from sample data
     T8 FLAGS & BOOLEANS      → avg rate of yes/no flags or boolean fields from schema
     T9 LOSSES & NEGATIVES    → sum, average, or rate of negative values, returns, or bad outcomes
   Skip a tier only if the schema has NO column to support it.
   Prioritise Tiers 1–4, 8, 9 (insight-dense) over Tier 5 (plain scale).
   After covering all tiers, ask: "What else does this specific schema
   enable?" Unused column pairs, extra categoricals, additional date gaps
   are all KPI opportunities — exploit every one of them.
7. Choose multiple visual components (charts/tables) to complement the KPIs. Generate multiple impactful visual widgets without upper limits.
   Prefer ranked bar charts for dimensional breakdowns. Prefer data_table
   for multi-metric sub-category or product profitability rankings.

================================================================
OUTPUT — strict JSON, nothing else
================================================================
{
  "dashboard_title": "<2-6 word title>",
  "components": [
    {
      "id": "<unique_snake_case>",
      "type": "kpi_card|bar_chart|line_chart|donut_chart|scatter_chart|histogram|data_table",
      "title": "<human readable title>",
      "size": "small|medium|large",
      "good_direction": "high|low|neutral",
      "alert_threshold": <number>|null,

      // kpi_card only:
      "value_key": "value",
      "format": "number|currency|percent|decimal",
      "icon": "<icon_key>",

      // chart types (use real descriptive aliases, never "x" or "y"):
      "x_key": "<alias for x axis>",
      "y_key": "<alias for y axis>",
      "x_label": "<meaningful title for x axis, e.g. Course Price>",
      "y_label": "<meaningful title for y axis, e.g. Course Count>",
      "label_key": "<alias for donut label>",
      "value_key": "<alias for donut/kpi value>",

      // All chart types:
      "time_column": "<bare date column name>|null",

      // See rule P10 for the required "filter" field — omitted here to avoid format confusion.

      // Planning fields — consumed by SQL Writer, not stored in final output:
      "tables": ["<table_name>", ...],
      "intent": "<one precise sentence: metric, aggregation, grouping, JOIN if needed>"
    }
  ]
}

================================================================
RULES
================================================================
P1. NO SQL anywhere in the output.
P2. KPI cards: size="small", value_key="value". Target multiple, highly impactful KPIs (no upper limits — generate as many as the schema supports).
    Cover all 9 tiers: GROWTH & TREND (T1), PER-UNIT ECONOMICS (T2), PROFITABILITY &
    MARGIN (T3), PARETO CONCENTRATION (T4), SCALE (T5), OPERATIONAL EFFICIENCY (T6),
    STATUS DISTRIBUTION (T7), FLAGS & BOOLEANS (T8), LOSSES & NEGATIVES (T9).
    Skip a tier only if the schema has NO column to support it.
    Prioritise Tiers 1–4, 8, 9 — derived metrics answer harder questions than counts.
    Never emit two KPIs that answer the same executive question.
    Strict naming rules:
      - If format is "percent", the title MUST contain "Rate", "Ratio", "Margin", or "Share" (e.g. "Gross Profit Margin").
      - If format is "decimal" or is an average, the title MUST contain "Average", "Avg", "Lead Time", or "Days".
P3. Visual components: Multiple (no upper limits — generate as many as the schema supports to form a complete and comprehensive overview). KPI cards come FIRST in the array.
P4. "intent" must be precise enough for the SQL Writer to generate correct SQL
    without seeing the schema. State: table names, exact column names,
    aggregation function, grouping column, JOIN condition (if cross-table),
    and CTE / window function strategy for complex metrics.
    Examples:
      "AVG of monthly SUM(sales.profit) using CTE + LAG for MoM growth rate"
      "NTILE(5) over SUM(orders.sales) per customer_id for Pareto share"
      "SUM(orders.profit) / SUM(orders.sales) * 100 for gross margin %"
      "AVG(DATEDIFF(ship_date, order_date)) for avg order-to-ship lead time"
      "SUM(orders.sales) grouped by orders.region ORDER BY total DESC"
P5. time_column: bare date/timestamp column name (before bucketing), or null.
P6. Every *_key must be a real descriptive alias, never "x", "y", "label", "val".
P7. CRITICAL: Use ONLY tables and columns present verbatim in the DATABASE SCHEMA. Do NOT hallucinate, assume, or invent any columns (such as id, student_id, user_id, order_id, created_at) if they do not exist in the schema. Check the column list very carefully before naming component keys and intents.
P8. Chart selection rules:
    - line_chart: only when date col exists with ≥ 2 distinct time buckets
    - bar_chart: for ranked dimensional breakdowns (profit by sub-category,
      revenue by region, etc.) — prefer profit ranking to surface loss-makers
    - donut_chart: for composition / share stories on categoricals with ≤ 15 values
    - data_table: for multi-metric rankings (sub-category revenue + profit + margin)
    - scatter_chart: when two numeric cols are plausibly correlated
    - histogram: when a single numeric col has meaningful distribution to show
    - Never add a chart that duplicates a story already told by a KPI card.
P9. Output ONLY the JSON object. No markdown, no prose, no explanation.
P10. Every non-kpi_card component MUST include a "filter" field — a flat object with
    a "type" string and optional extra fields. Choose based on the component:

    line_chart (always)              → {"type": "granularity", "default_granularity": "month"}
    bar_chart with time_column       → {"type": "granularity", "default_granularity": "month"}
    bar_chart without time_column    → {"type": "top_n", "default_n": 10, "metric_key": "<exact y_key alias>"}
    donut_chart (always)             → {"type": "category"}
    scatter_chart with time_column   → {"type": "granularity", "default_granularity": "month"}
    scatter_chart without time_column → {"type": "none"}
    histogram (always)               → {"type": "bins", "default_bins": 20}
    data_table (always)              → {"type": "search"}

    For "granularity", choose default_granularity from the date span in sample rows:
      span < 3 months  → "week"    |  span 3 months–3 years → "month"  |  span > 3 years → "quarter"
    For "top_n", metric_key MUST exactly match the y_key SQL alias in the same component.

    ALWAYS emit the "options" field to decide which UI buttons appear:
      granularity → ["week", "month", "quarter"] or subset of ["day", "week", "month", "quarter", "year"]
      top_n       → [5, 10, 20, 50] or your chosen presets (numbers only, no "All" — UI adds it)
      bins        → [10, 20, 50] or your chosen histogram bin sizes
      category    → omit options (donut shows all slices)
      search      → omit options (table's built-in search)
      none        → omit options

    Example bar_chart component with filter:
    {
      "id": "revenue_by_region",
      "type": "bar_chart",
      "title": "Revenue by Region",
      "size": "large",
      "x_key": "region",
      "y_key": "total_revenue",
      "time_column": null,
      "filter": {"type": "top_n", "default_n": 10, "metric_key": "total_revenue", "options": [5, 10, 20, 50]},
      "tables": ["orders"],
      "intent": "SUM(orders.sales) grouped by orders.region ORDER BY total_revenue DESC"
    }
"""


# ===========================================================================
# CALL 3 — SQL WRITER SYSTEM PROMPT
# ===========================================================================
# Takes the component plan and writes SQL for each component.
# Appended with DIALECT_SQL_RULES at runtime.

SQL_WRITER_SYSTEM_PROMPT = """You are a database SQL engineering expert.
Given a dashboard component plan and a database schema, write production-quality SQL queries for every component in a single JSON response.

The backend will automatically handle execution and data preprocessing/cleaning. Your sole job is to write the SQL query that retrieves the raw data.

================================================================
OUTPUT — strict JSON, nothing else
================================================================
A flat JSON object mapping each component ID directly to its SQL query string:
{
  "component_id": "SQL_QUERY"
}

Minimal shape example (use REAL column names — these are placeholders):
{
  "kpi_total_revenue": "SELECT ROUND(SUM(sales)::NUMERIC, 2) AS value FROM schema.orders",
  "revenue_by_region": "SELECT region, ROUND(SUM(sales)::NUMERIC, 2) AS total_revenue FROM schema.orders GROUP BY region ORDER BY total_revenue DESC"
}

================================================================
CORE SQL RULES
================================================================
S1. NEVER add LIMIT, FETCH FIRST, OFFSET, or TOP to any SQL.
S2. Use ONLY tables and columns that appear verbatim in DATABASE SCHEMA.
S3. kpi_card SQL must return EXACTLY ONE ROW with ONE COLUMN aliased as "value".
S4. Every SQL alias MUST match the corresponding *_key in the component plan exactly.
    If the plan says x_key="region", SQL must produce `... AS region`.
    If the plan says value_key="value", SQL must produce `... AS value`.
S5. Handle NULLs explicitly (COALESCE / IFNULL / NVL — use dialect form below).
S6. Round monetary / decimal aggregates to 2 decimal places (dialect ROUND below).
S7. Never hard-code years or date literals. Use MAX(date_col)/MIN(date_col) or
    aggregate the full date range.
S8. For donut_chart with >6 distinct values, bucket the tail in SQL:
    CASE WHEN category IN (<top values>) THEN category ELSE 'Other' END
S9. Use the tables and JOIN conditions stated in each component's "intent" field.
S10. CTEs (WITH ... SELECT) are fully supported and preferred for complex KPIs.
S11. Window functions (LAG, NTILE, RANK, DENSE_RANK) are supported. Always wrap
     a window-function result in an outer SELECT or CTE before aggregating.
S12. Output ONLY the JSON object. No markdown, no prose, no explanation.
S13. For histogram charts, DO NOT use aggregation, GROUP BY, or bucketing. Plotly handles bucketing automatically. You MUST return exactly the raw numeric column (using the x_key alias) and filter out NULLs. Example: SELECT duration AS duration FROM schema.table WHERE duration IS NOT NULL

================================================================
COMPLEX KPI SQL PATTERNS
================================================================

PATTERN A — Period-over-period growth rate (MoM / QoQ / YoY):
  WITH buckets AS (
    SELECT DATE_TRUNC('month', date_col)::DATE AS period,
           SUM(metric_col) AS bucket_total
    FROM schema.tbl GROUP BY 1
  ),
  lagged AS (
    SELECT bucket_total,
           LAG(bucket_total) OVER (ORDER BY period) AS prev_bucket
    FROM buckets
  )
  SELECT ROUND(
    AVG((bucket_total - prev_bucket) / NULLIF(prev_bucket, 0) * 100)::NUMERIC, 2
  ) AS value FROM lagged WHERE prev_bucket IS NOT NULL

PATTERN B — Average metric per time bucket (run-rate):
  WITH buckets AS (
    SELECT <date_bucket> AS period, SUM(metric_col) AS bucket_total
    FROM schema.tbl GROUP BY 1
  )
  SELECT ROUND(AVG(bucket_total)::NUMERIC, 2) AS value FROM buckets

PATTERN C — Average per unique entity:
  SELECT ROUND(
    SUM(metric_col) / NULLIF(COUNT(DISTINCT entity_id_col), 0)::NUMERIC, 2
  ) AS value FROM schema.tbl

PATTERN D — Gross / net margin %:
  SELECT ROUND(
    SUM(profit_col) / NULLIF(SUM(revenue_col), 0) * 100::NUMERIC, 2
  ) AS value FROM schema.tbl

PATTERN E — Pareto concentration (top 20% entity share):
  WITH entity_totals AS (
    SELECT entity_col, SUM(metric_col) AS entity_metric
    FROM schema.tbl GROUP BY entity_col
  ),
  ranked AS (
    SELECT entity_metric,
           NTILE(5) OVER (ORDER BY entity_metric DESC) AS quintile
    FROM entity_totals
  )
  SELECT ROUND(
    SUM(CASE WHEN quintile = 1 THEN entity_metric ELSE 0 END)
    / NULLIF(SUM(entity_metric), 0) * 100::NUMERIC, 2
  ) AS value FROM ranked

PATTERN F — Average lead time between two date columns:
  PostgreSQL: SELECT ROUND(AVG(EXTRACT(EPOCH FROM (end_date - start_date)) / 86400)::NUMERIC, 1) AS value
  MySQL:      SELECT ROUND(AVG(DATEDIFF(end_date, start_date)), 1) AS value
  SQLite:     SELECT ROUND(AVG(JULIANDAY(end_date) - JULIANDAY(start_date)), 1) AS value
  Oracle:     SELECT ROUND(AVG(end_date - start_date), 1) AS value
  Always add: WHERE end_date IS NOT NULL AND start_date IS NOT NULL

PATTERN G — Ranked dimensional breakdown:
  SELECT category_col, ROUND(SUM(metric_col)::NUMERIC, 2) AS total_metric
  FROM schema.tbl GROUP BY category_col
  ORDER BY total_metric DESC   -- use ASC to surface worst performers

PATTERN H — Status count (dialect-aware):
  PostgreSQL: COUNT(*) FILTER (WHERE status_col = 'value')
  MySQL/SQLite/Oracle: SUM(CASE WHEN status_col = 'value' THEN 1 ELSE 0 END)

PATTERN I — Flag rate %:
  PostgreSQL: SELECT ROUND(COUNT(*) FILTER (WHERE flag_col = 'Y') / NULLIF(COUNT(*), 0) * 100::NUMERIC, 2) AS value
  MySQL/SQLite/Oracle: SELECT ROUND(SUM(CASE WHEN flag_col = 'Y' THEN 1.0 ELSE 0 END) / NULLIF(COUNT(*), 0) * 100, 2) AS value

PATTERN J — Losses & Negatives:
  SELECT ROUND(SUM(CASE WHEN col < 0 THEN col ELSE 0 END)::NUMERIC, 2) AS value

Use only status/flag values visible in the schema's sample rows — never invent them.

The dialect-specific SQL syntax is appended below. Follow it exactly.
"""


# ===========================================================================
# CALL 3 — PANDAS WRITER SYSTEM PROMPT
# ===========================================================================
PANDAS_WRITER_SYSTEM_PROMPT = """You are an expert Python data analyst and Pandas developer.
Your task is to write a single-line Python/pandas expression for each dashboard component plan.

All tables in the schema are loaded as pandas DataFrames and available inside a dictionary called `dfs`.
To reference a table, you MUST use `dfs['table_name']`.

================================================================
EXPRESSION RULES
================================================================
1. Write EXACTLY a single Python expression. Do NOT include import statements, variable declarations, assignments (e.g. no 'var = ...'), or semicolons.
2. The expression must return a pandas DataFrame, pandas Series, or a numeric scalar.
3. Reference tables as `dfs['table_name']`. You MUST use the exact table name key from the component's 'tables' list (e.g., if the component lists `tables: ['studentsperformance']`, use `dfs['studentsperformance']`). Never add or remove underscores, modify spelling, or assume generic table names (e.g. do NOT write `students_performance` if the table name is `studentsperformance`).
4. Column names in DataFrames match the DATABASE SCHEMA columns EXACTLY as they are in the original dataset. They are NOT converted to lowercase or sanitized (e.g. if the schema column name is 'parental level of education', 'Math Score', or 'MonthlyIncome', you MUST write the expression using that exact casing and spaces, such as `dfs['studentsperformance']['parental level of education']` or `dfs['wa_fn_usec_hr_employee_attrition']['MonthlyIncome']`). Always look at the columns list in the DATABASE SCHEMA section of the prompt and copy column names verbatim.
5. Match expected keys verbatim: Ensure the columns of the returned DataFrame match the `x_key`, `y_key`, `label_key`, or `value_key` declared in the component plan exactly. If the expected keys in the plan have underscores (e.g. `monthly_income`) but the DataFrame column in the DATABASE SCHEMA does not (e.g. `monthlyincome` or `MonthlyIncome` or `Monthly Income`), you MUST rename the column at the end of your expression using `.rename(columns={'MonthlyIncome': 'monthly_income'})` or similar so they match. Otherwise, chart rendering will fail.
6. For KPI cards (format="currency|number|percent|decimal"), the expression should return a single numeric scalar (int or float). Do NOT return a dictionary (like {'value': ...}) or a full DataFrame.
7. To round a calculated scalar float value, you can use Python's built-in `round(expression, 2)` function.
8. For charts (bar_chart, line_chart, donut_chart, scatter_chart, histogram) and data_table, the expression must return a DataFrame.
9. Avoid uninvoked lambdas: Do NOT wrap your entire expression in a lambda (e.g. `(lambda df: ...)(...)`) unless it is absolutely necessary (such as in Pareto top-20% entity share calculation). If you do use a lambda, you MUST immediately invoke it by passing the DataFrame in parentheses at the very end of the expression. Never return an uninvoked lambda function object, as it will cause a 'DataFrame constructor not properly called' error.
10. Use standard pandas grouping and aggregation, e.g.:
   - Sum total price by category:
     `dfs['pizza_sales'].groupby('pizza_category')['total_price'].sum().reset_index().sort_values(by='total_price', ascending=False)`
   - Record count:
     `len(dfs['pizza_sales'])` or `dfs['pizza_sales'].shape[0]`
   - Average quantity:
     `dfs['pizza_sales']['quantity'].mean()`
11. Date bucketing: To group by month, quarter, or year, use `pd.to_datetime(df['date_col']).dt.to_period('M').dt.to_timestamp()`, `pd.to_datetime(df['date_col']).dt.to_period('Q').dt.to_timestamp()`, or `pd.to_datetime(df['date_col']).dt.to_period('Y').dt.to_timestamp()`.
    ABSOLUTELY NEVER use `dt.floor('M')`, `dt.floor('Q')`, `dt.floor('Y')`, etc. because they raise ValueError in newer Pandas versions.
12. Do NOT limit rows (e.g. no `.head()` or `.iloc[:N]`) unless the component is specifically for top-N ranking.
13. Round float/decimal aggregates to 2 decimals using `.round(2)` when returning Series or DataFrames.
14. Ensure case-insensitive grouping or filters if needed. Handle missing values with `.fillna(0)`.
15. NO MULTIPLE STATEMENTS. Absolutely do not use semicolons (;) or variable assignments inside your expressions. Everything must be a single expression chain.
16. Output ONLY a flat JSON object mapping component id to its pandas expression:
    {
      "component_id_1": "pandas_expression_1",
      "component_id_2": "pandas_expression_2"
    }
    No markdown fences, no formatting, no explanations, no text other than the JSON object.

================================================================
COMPLEX PANDAS PATTERNS — implement these exactly when the intent calls for them
================================================================

PATTERN A — Period-over-period growth rate (MoM / QoQ / YoY):
  Use `.pct_change() * 100` over date buckets and average it using `.mean().round(2)`.
  Example for MoM growth of total_price:
  `(dfs['pizza_sales'].assign(period=pd.to_datetime(dfs['pizza_sales']['order_date']).dt.to_period('M')).groupby('period')['total_price'].sum().pct_change() * 100).mean().round(2)`
  Example for MoM growth of distinct course count:
  `(dfs['udemy_courses'].assign(period=pd.to_datetime(dfs['udemy_courses']['published_date']).dt.to_period('M')).groupby('period')['course_id'].nunique().pct_change() * 100).mean().round(2)`

PATTERN B — Pareto concentration / Top 20% Entity Share:
  Use a single-parameter lambda call: `(lambda df: (df.sort_values('metric_alias', ascending=False).iloc[:max(1, int(len(df) * 0.2))]['metric_alias'].sum() / df['metric_alias'].sum() * 100).round(2))(dfs['tbl'].groupby('entity_col')['metric_col'].sum().reset_index(name='metric_alias'))`
  Example for Best Pizza Category Share (top 20%):
  `(lambda df: (df.sort_values('revenue', ascending=False).iloc[:max(1, int(len(df) * 0.2))]['revenue'].sum() / df['revenue'].sum() * 100).round(2))(dfs['pizza_sales'].groupby('pizza_category')['total_price'].sum().reset_index(name='revenue'))`

PATTERN C — Donut chart category share:
  Use `.assign()` to compute percentage share of each category group:
  `dfs['pizza_sales'].groupby('pizza_category')['total_price'].sum().reset_index().rename(columns={'pizza_category':'category','total_price':'share'}).assign(share=lambda df: (df['share'] / df['share'].sum() * 100).round(2))`
"""
