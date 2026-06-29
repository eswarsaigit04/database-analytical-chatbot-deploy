# Backend Improvement Backlog

## Redis — Distributed Shared Cache

**Why:** The current in-memory caches (`_list_cache` in `db_registry.py`, `_sync_status` in
`metadata_pipeline.py`, `_db_registry` and `_pools` in `connection_manager.py`) are all
per-process Python dicts. They work with a single Gunicorn worker but will diverge and
cause stale-data bugs the moment you scale to multiple workers or multiple server instances.

**What to replace with Redis:**
- `_sync_status` in `pipeline/metadata_pipeline.py` — db_id → live pipeline progress (step, message, status).
  With multiple workers, the worker running the pipeline and the worker serving the status poll are different
  processes with different `_sync_status` dicts. Redis with a 10-minute TTL fixes this.
- `_generation_locks` in `api/routes/dashboard/context.py` — per-(org:db) threading.Lock that prevents
  concurrent LLM dashboard generation. A threading.Lock only blocks within one process. With 2+ workers,
  both can generate simultaneously, doubling LLM cost. Needs Redis distributed lock (SETNX with TTL).
- `_live_refresh_last` in `api/routes/dashboard/context.py` — per-(org:db) rate-limit timestamp for live
  dashboard refresh. Per-process means each worker allows a full refresh independently — the 25s rate limit
  is bypassed. Redis SETEX with 25s TTL makes it process-agnostic.

**How it fixes things:**
- All workers/instances read and write from one shared store
- Built-in TTL means stale entries auto-expire without explicit invalidation code
- Pipeline progress visible across workers (no more "syncing on one worker, synced on another")
- Rate limiting and generation locks actually work across all workers

**When to do it:** When scaling to 2+ Gunicorn workers or deploying multiple backend instances.

**Implementation notes:**

- Add `redis` to `requirements.txt`
- Add `REDIS_URL` env var (e.g. `redis://localhost:6379`)
- Add Redis service to `docker-compose.yml`
- Use `redis.from_url(os.getenv("REDIS_URL"))` for the client
- Serialize/deserialize with `json.dumps` / `json.loads`
- Use `SETEX key ttl value` for TTL-based entries
- Use `DEL key` for explicit invalidation

---

## Connection Pool — Per-DB-ID Initialization Lock

**File:** `pipeline/connection_manager.py` — `_init_pool()`

**Problem:** A single global `_pool_lock` protects all pool initializations. The retry loop
(up to 3 attempts with 2s + 4s + 8s sleep) holds this lock the entire time. If one DB's
host is unreachable, ALL other DBs are blocked from initializing their pools for up to 14
seconds.

**Fix:** Replace the global lock with per-db_id locks:
```python
_pool_locks: Dict[str, threading.Lock] = {}
_pool_locks_meta = threading.Lock()   # only for creating per-db locks

def _get_pool_lock(db_id: str) -> threading.Lock:
    with _pool_locks_meta:
        if db_id not in _pool_locks:
            _pool_locks[db_id] = threading.Lock()
        return _pool_locks[db_id]
```
Then in `_init_pool`, replace `with _pool_lock:` with `with _get_pool_lock(db_id):`.
Each DB initializes independently. One DB's retry delay never blocks another.

**When to do it:** Before adding more registered databases per org, or if users report
slow first-query latency after connecting multiple DBs simultaneously.

---

## Dashboard Generation Latency — Analysis & Improvements

**Observed total: 183.58 seconds** for a 3-table database (orders, people, returns).

### Time Breakdown

| Phase | Duration | % of Total |
|-------|----------|-----------|
| Schema Discovery | ~88s | 48% |
| Dashboard Planning LLM | 41.7s | 23% |
| SQL Writing LLM | 19.6s | 11% |
| Execution + SQL Repair | ~29s | 16% |
| Store cleanup / misc | ~5s | 3% |

---

### Steps to Remove Entirely

**1. Second sample-row query per table**
Each table fetches sample rows with two queries: `ORDER BY date ASC LIMIT 4` then
`ORDER BY date DESC LIMIT 4` reversed. One query is sufficient to understand schema
shape. Remove the second query. Saves ~1.5s per table.

**2. `COUNT(DISTINCT col)` before `SELECT DISTINCT col`**
For low-cardinality columns the code runs two sequential queries: one to count distinct
values, then one to fetch them. Just run `SELECT DISTINCT col` and use `len(results)` as
the cardinality. Eliminates one query per low-cardinality column (~10–12 columns affected).

**3. Stats queries for ID-like columns**
`row_id`, `order_id`, `product_id`, `customer_id`, `postal_code` receive full
`null_pct / min / max / avg / negative_count` stat queries. These are identifier columns —
their stats add no value to dashboard planning. Skip stats for columns whose names match
an ID heuristic (suffix `_id`, exact names `row_id`, `postal_code`). Saves 2–3 queries
per table.

**4. Domain Detection LLM call (~1.5s)**
The domain result (`sales`) is trivially derivable from table names (`orders`, `returns`,
`products`). Replace the LLM call with a keyword-to-domain lookup dict. Saves ~1.5s and
one LLM round-trip entirely.

**5. Cardinality queries for obviously high-cardinality columns**
Columns like `city`, `product_name`, `postal_code`, `customer_name`, `customer_id`,
`product_id` signal high cardinality from their names. The code still runs
`COUNT(DISTINCT col)` to confirm before skipping distinct-value fetch. Skip the count
query entirely for these using a column-name heuristic list. Saves 1 query per column
(~6–8 columns per schema).

---

### Steps to Improve (keep but make faster)

**1. Parallelize all schema discovery queries (biggest win)**
~40 queries per dashboard run sequentially at 0.5–1.5s each, totalling ~68s for orders
alone. All are independent reads. Running them with `concurrent.futures.ThreadPoolExecutor`
(bounded to pool size) would reduce orders table profiling from ~68s to ~5–10s.
Estimated saving: **50–60 seconds**.

**2. Batch numeric stats into one query**
Instead of one `SELECT null_pct, min, max, avg, negative_count FROM table` per numeric
column, combine all numeric columns into a single SELECT with conditional aggregates.
Reduces N queries (one per numeric col) to 1 query per table.
```sql
SELECT
  ROUND(SUM(CASE WHEN "sales" IS NULL THEN 1.0 ELSE 0 END)/COUNT(*)*100,1) AS sales_null_pct,
  MIN("sales") AS sales_min, MAX("sales") AS sales_max, AVG("sales") AS sales_avg,
  ROUND(SUM(CASE WHEN "profit" IS NULL THEN 1.0 ELSE 0 END)/COUNT(*)*100,1) AS profit_null_pct,
  ...
FROM "public"."orders"
```

**3. Use PostgreSQL `pg_stats` catalog instead of profiling queries**
`pg_stats` has `n_distinct`, `most_common_vals`, `null_frac`, and `histogram_bounds`
already computed by `ANALYZE`. One query to `pg_catalog.pg_stats WHERE tablename = X`
per table could replace the entire per-column profiling phase (all 40+ queries → 1 query
per table). Only fall back to live queries if `pg_stats` has no data (table not yet
analyzed).

**4. Cache schema profile results**
After the first dashboard generation, the profiling result (cardinality, stats, distinct
values) is unlikely to change between requests. Cache it keyed by `(db_id, table_name)`
with a ~10-minute TTL. Subsequent dashboard generations skip the 88s schema phase
entirely.

**5. Pre-validate LLM-generated SQL before execution**
`gross_margin_kpi` failed twice with a trivially detectable syntax error
(`NULLIF(SUM(sales, 0))` — wrong argument position). Two repair LLM calls later it
succeeded, but this single component took 28.4 seconds. A lightweight regex or
`sqlglot.parse` check before execution catches structural errors instantly without an LLM
round-trip. Only fall back to LLM repair for errors that can't be caught statically.

**6. Increase connection pool size**
Pool exhaustion was logged at 10:58:54 when dashboard execution ran 12 queries in
parallel. The pool was sized for sequential use. Increase pool size to match the expected
parallelism of dashboard query execution (at least 12–16 connections per db_id).

**7. Trim LLM planner context**
DashboardPlanner receives ~8,769 chars of human message containing full schema profile
data. Removing stats for ID columns, skipping zero-null columns from null-pct entries,
and omitting cardinality for known high-cardinality columns would shrink this noticeably
and may reduce planning latency below 41.7s.

---

### Estimated Impact if All Applied

| Fix | Saves |
|-----|-------|
| Parallelize schema discovery | ~55s |
| Batch numeric stats | ~10s |
| pg_stats catalog (or cache) | ~88s (on repeat) |
| Remove duplicate sample query | ~3s |
| Remove ID-column stats | ~5s |
| Remove domain detection LLM | ~2s |
| Pre-validate SQL (avoid repair) | ~20s (when errors occur) |
| **Total (first run)** | **~95s → target ~90s** |
| **Total (cached run)** | **~183s → target ~20–30s** |

---

## Donut Chart Column Eligibility — Three-Layer Rule Engine

Column eligibility for the donut chart (and charts in general) should be split into three
layers that fire in order. Conflating them causes filtering bugs.

| Layer | When it fires | What it controls |
|---|---|---|
| L1 — Chart-level gate | Before any dropdown renders | Is donut valid for *this dataset*? |
| L2 — Column-level filter | Populating the dropdown | Which columns are candidates for "Category" |
| L3 — Operation-level filter | After column is picked | Which aggregation/display modes are valid |

---

### Current State (implemented in `customizekpi/widgetConfig.ts`)

| Rule | Status |
|---|---|
| Data type must be text / bool / categorical | ✅ `!isTextCol && !isBooleanCol` blocks |
| Max cardinality ≤ 10 | ✅ Hard block via `distinct_count > 10` |
| Min cardinality ≥ 2 | ✅ Hard block via `distinct_count < 2` |
| Identifier heuristic (PK, FK, `_id` suffix) | ✅ `isIdCol()` |
| Audit column exclusion | ✅ `isAuditCol()` |
| Date columns blocked | ✅ `isDateCol()` |
| Continuous numeric columns blocked | ✅ covered by the text/bool type gate |
| Count / Percentage toggle (L3b) | ✅ `CountPctToggle` — always sends COUNT(*) to backend |

---

### Can Implement (schema already has the data)

**L2 Rule — Boolean both-values gate**
`unique_values` is already stored for boolean columns. If `unique_values.length < 2`,
the column has only one observed value and is a cardinality-1 case. Add one condition
to the donut xCols filter in `widgetConfig.ts`.

**L1 — "No eligible columns" empty state**
`getXCols()` already returns an empty array when all columns fail the filter. Render an
inline message in `configurecolumns/index.tsx` ("No categorical columns with 2–10 unique
values found in this table") instead of an empty dropdown. Zero schema changes.

**L2 Rule — Cardinality soft warn (11–20 range)**
Change the hard block at `distinct_count > 10` to a soft warn between 11–20 with an
orange label and tooltip. Auto-group the tail as "Other" in the SQL
(`CASE WHEN rank <= 9 THEN category ELSE 'Other' END`). The `distinct_count` field is
already in schema JSON. Hard-block only at `> 20`.

**L3b — Restrict aggregations when value column is added**
If/when a measure column is added to donut, hard-block Min/Max/Median in `AggFuncDropdown`
(they don't compose into a part-to-whole total) and soft-warn Average (slices won't
sum to a meaningful whole). Pure frontend logic — no schema changes.

---

### Cannot Implement (schema gaps — need extractor changes)

**L1 + L2 Rule 4 — Row count / uniqueness ratio**
Both need `total_rows` per table. The schema extractor doesn't store this yet.
Without it, the "5 rows / 5 unique values = behaves like an ID" pattern can't be
detected when the column name doesn't match the identifier heuristic.
**Fix:** Add one `COUNT(*)` query per table during extraction, stored as `total_rows`.

**L2 Rule 6 — Null ratio**
`nullable: bool` comes from the schema definition, not observed data. Getting the actual
null fraction requires `COUNT(*) - COUNT(col)` per column during extraction. Low priority
unless high-null columns become a reported problem.

**L2 Rule 11 — Dominance / skew warning**
Knowing "one category holds 90% of rows" requires per-category row counts. Would need
a `value_counts` distribution stored during extraction (top-N categories with frequencies).
Significant extraction cost and schema data growth — defer until a profiling pipeline
is built.

**L3a — Measure column non-negative validation**
Checking `SUM(value) >= 0` per category requires executing a live query.
Cannot be done statically from schema metadata.

---

### Recommended Next Steps (ordered by effort vs. impact)

1. **Boolean both-values gate** — one line in `widgetConfig.ts`, fixes an existing edge case.
2. **"No eligible columns" empty state** — one `if` block in `configurecolumns/index.tsx`, zero schema work, big UX improvement.
3. **Add `total_rows` to schema extractor** — one `COUNT(*)` per table, unlocks the uniqueness-ratio rule and L1 row-count gate.
4. **Cardinality soft warn + Top-N bucketing** — after #3, change hard block to soft warn and implement "Other" grouping in SQL generation.
