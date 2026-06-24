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
