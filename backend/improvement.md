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

## Dashboard Generation — Parallelize Per-Table Prefetch

**File:** `api/routes/dashboard/executor.py` — `_run_pipeline()` (~line 580)

**Problem:** Before the LLM call, sample rows, column stats, and temporal coverage are fetched for each table in a sequential `for` loop. With N tables this means N×3 SQL queries in series before the LLM even starts.

**Fix:** Wrap the per-table work in a `ThreadPoolExecutor` so all tables are prefetched concurrently:

```python
def _prefetch_table(table):
    name = table.get("table_name", "")
    if not name:
        return
    cols = table.get("columns", [])
    table["sample_rows"] = _fetch_sample_rows(
        table_name=name, schema_name=schema_name,
        db_id=db_id, db_type=db_type, n=4, columns=cols,
    )
    try:
        table["column_stats"] = _collect_column_stats(
            table_name=name, schema_name=schema_name,
            db_id=db_id, db_type=db_type, columns=cols,
        )
        table["row_count"] = table["column_stats"].get("__table__", {}).get("total_rows", 0)
    except Exception as e:
        logger.warning(f"dashboard: _collect_column_stats failed for {name}: {e}")
        table["column_stats"] = {}
        table["row_count"] = 0
    date_cols = [
        c["name"] for c in cols
        if c.get("name") and any(kw in c.get("type", "").upper() for kw in ("DATE", "TIME", "STAMP"))
    ]
    if date_cols:
        try:
            table["temporal_coverage"] = _collect_temporal_coverage(
                table_name=name, schema_name=schema_name,
                db_id=db_id, db_type=db_type, date_columns=date_cols,
            )
        except Exception as e:
            logger.warning(f"dashboard: _collect_temporal_coverage failed for {name}: {e}")
            table["temporal_coverage"] = {}

with ThreadPoolExecutor(max_workers=min(len(tables), 4)) as prefetch_pool:
    list(prefetch_pool.map(_prefetch_table, tables))
```

**Impact:** High — reduces pre-LLM phase from N×T to T (all tables fetched in parallel).

**When to do it:** Any time dashboards are slow on schemas with more than 3–4 tables.

---

## Dashboard Generation — Increase PostgreSQL Pool Size

**File:** `pipeline/connection_manager.py` — `_build_postgres_pool()` (line 151)

**Problem:** `ThreadPoolExecutor(max_workers=6)` runs 6 component workers in parallel, but the pool cap is 5. At least 1 worker always waits, triggering exponential backoff retries (0.2s → 1s) before a direct fallback connection is opened — adding dead wait time to every generation.

**Fix:**
```python
# Before
pool = pg_pool.ThreadedConnectionPool(0, 5, conn_str)

# After
pool = pg_pool.ThreadedConnectionPool(0, 8, conn_str)
```

**Note:** Verify your managed PostgreSQL plan allows enough total connections before increasing. DigitalOcean reserves slots for the superuser — check `max_connections` on the cluster and leave headroom for other services.

**Impact:** Medium — eliminates pool-wait delays during parallel component execution.

**When to do it:** When the connection plan allows it, or when pool exhaustion warnings appear in logs.

---

## Dashboard Generation — Reduce SQL Repair Retries

**File:** `api/routes/dashboard/executor.py` — line 98

**Problem:** Each failed component can make up to 3 LLM repair calls + 3 SQL executions (`MAX_EXEC_RETRIES = 3`). The third attempt rarely succeeds if the second didn't, so it just adds latency.

**Fix:**
```python
# Before
MAX_EXEC_RETRIES = 3

# After
MAX_EXEC_RETRIES = 2
```

**Impact:** Low-medium — saves 1 LLM repair call per bad component. Meaningful when several components fail at once.

**When to do it:** Anytime — low risk change.
