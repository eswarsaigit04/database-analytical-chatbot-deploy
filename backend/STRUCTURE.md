# Backend — Folder Structure & File Reference

**Stack:** Python 3.11+ · Flask 3 · PostgreSQL · ChromaDB · OpenRouter LLM  
**Entry point:** `python main.py` (dev) · `gunicorn main:app` (prod)

---

## Folder Tree

```
backend/
├── main.py                          ← Flask app entry point
├── requirements.txt                 ← Python dependencies
├── .env.example                     ← Environment variable template
│
├── api/                             ← HTTP layer (routes only)
│   └── routes/
│       ├── chat.py                  ← /query, /query/stream, /cache/*, /sync-schema
│       ├── database.py              ← /api/db/*
│       ├── history.py               ← /api/chats/*
│       └── settings.py              ← /api/org/settings
│
├── core/                            ← Business logic
│   ├── orchestrator.py              ← 10-step agent pipeline controller
│   ├── session_memory.py            ← Per-session state dataclass
│   └── query_handler.py             ← Legacy SQL execution helpers
│
├── agents/                          ← One agent per pipeline step
│   ├── classification_agent.py
│   ├── greet_agent.py
│   ├── query_reformulator_agent.py
│   ├── query_splitter_agent.py
│   ├── retrieval_agent.py
│   ├── query_understanding_agent.py
│   ├── db_query_classifier_agent.py
│   ├── sql_generator_agent.py
│   ├── sql_critic_agent.py
│   ├── summary_agent.py
│   ├── python_router_agent.py
│   ├── analysis_agent.py
│   ├── python_critic_agent.py
│   └── llm_calls/                   ← One LLM caller per agent
│       ├── open_router_llm.py
│       ├── nvidia_llm.py
│       ├── local_gemma.py
│       ├── classification_agent_llm.py
│       ├── analysis_agent_llm.py
│       ├── db_query_classifier_agent_llm.py
│       ├── greet_agent_llm.py
│       ├── python_critic_agent_llm.py
│       ├── python_router_agent_llm.py
│       ├── query_reformulator_agent_llm.py
│       ├── query_splitter_agent_llm.py
│       ├── query_understanding_agent_llm.py
│       ├── rag_llm_call.py
│       ├── rag_llm_call_org.py
│       ├── sql_critic_agent_llm.py
│       ├── sql_generator_agent_llm.py
│       └── summary_agent_llm.py
│
├── pipeline/                        ← DB registration & schema metadata
│   ├── connection_manager.py
│   ├── db_registry.py
│   ├── metadata_pipeline.py
│   ├── extractor.py
│   ├── discovery.py
│   └── description_generator.py
│
├── services/                        ← Shared infrastructure singletons
│   ├── llm_call.py
│   ├── llm_service.py
│   ├── vector_store.py
│   ├── semantic_cache.py
│   └── retriever.py
│
├── tools/                           ← Execution utilities
│   ├── sql_execution_tool.py
│   ├── csv_writer_tool.py
│   └── code_executor.py
│
├── storage/                         ← PostgreSQL persistence
│   ├── schema_manager.py
│   ├── schema_setup.py
│   ├── chat_store.py
│   └── org_store.py
│
├── auth/
│   └── routes.py                    ← JWT auth blueprint + require_auth decorator
│
└── utils/
    ├── logger.py                    ← App-wide logger instance
    └── token_tracker.py             ← Per-query LLM token usage tracker
```

---

## File Descriptions

### Root Files

#### `main.py`
Flask application factory and startup.

- Creates the `Flask` app, configures `CORS` (from `CORS_ORIGINS` env var) and `Flask-Limiter` (500/hour global, 20/minute on chat endpoints).
- Initialises shared singletons: `VectorStore`, `Orchestrator`, `SemanticCache`.
- Calls `_restore_connection_pools()` to re-hydrate all registered DB connection pools from the `registered_databases` table so they work immediately after a server restart.
- Ensures all PostgreSQL tables exist (`ensure_chat_tables`, `ensure_org_tables`, `_ensure_users_table`).
- Registers all blueprints with their URL prefixes.

#### `requirements.txt`
All Python package dependencies with pinned versions. Key packages: Flask, Flask-Cors, Flask-Limiter, psycopg2-binary, chromadb, openai, httpx, bcrypt, PyJWT, cryptography, pandas, plotly, python-dotenv.

#### `.env.example`
Template for the `.env` file. Variables required before running:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string for the main app DB (users, chats, org settings, registered DBs) |
| `JWT_SECRET` | Secret key for signing/verifying JWT tokens |
| `OPENROUTER_API_KEY` | API key for OpenRouter LLM calls |
| `CACHE_ENABLED` | Enable/disable semantic query cache (default: true) |
| `CACHE_SIMILARITY_THRESHOLD` | Cosine distance threshold for cache hits (default: 0.12) |
| `CACHE_TTL_HOURS` | Cache entry lifetime in hours (default: 24) |
| `CORS_ORIGINS` | Comma-separated allowed origins or `*` for dev |
| `LIMITER_STORAGE_URI` | Redis URI for rate limiter (default: in-memory) |

---

### `api/routes/`

Thin Flask blueprints — **no business logic**. Each file maps to one domain. All routes require the `@require_auth` decorator (JWT validation).

#### `chat.py`  ·  Blueprint: `ai_chat`

Registered at the root prefix `/`.

| Route | Method | What it does |
|---|---|---|
| `/query` | POST | Blocking chat. Receives query + db context, runs the orchestrator pipeline, returns the full result in one response. |
| `/query/stream` | POST | **SSE streaming chat.** Spawns a worker thread that runs the orchestrator. Progress events are sent as SSE `data:` lines while the pipeline runs, then a `final` event with the complete result. The frontend reads this to show live step indicators. |
| `/sync-schema` | POST | Loads a `table_metadata_descriptions.json` file and indexes it into the vector store for a given org+db. |
| `/inspect-schema` | GET | Returns all tables currently indexed in the vector store for an org+db. Used by the Schema browser page. |
| `/reset-schema` | POST | Deletes all vector store entries for an org+db, then re-indexes from the metadata JSON file. |
| `/cache/invalidate` | POST | Deletes all semantic cache entries for an org+db from ChromaDB (PostgreSQL data untouched). |
| `/cache/stats` | GET | Returns cache hit/miss counts and hit rate for an org+db. |

Also exports `init_chat_routes(orchestrator, vector_store, semantic_cache)` — called by `main.py` to inject shared singletons.

#### `database.py`  ·  Blueprint: `db_mgmt`  ·  Prefix: `/api/db`

| Route | Method | What it does |
|---|---|---|
| `/test-connection` | POST | Tests DB credentials without saving anything. Returns success/error. |
| `/get-schemas` | POST | Lists available schema names in the target database (e.g. `public`, `sales`, `hr`). Used to populate a dropdown before registration. |
| `/register` | POST | Saves DB config (encrypted) to `registered_databases`, registers connection pool, and kicks off the metadata pipeline in a background thread. Returns `{ db_id, status: "syncing" }`. |
| `/list` | GET | Lists all registered databases for the authenticated org with sync status and timestamps. |
| `/sync-status` | GET | Returns the current pipeline sync status for a `db_id` (polling endpoint). |
| `/sync` | POST | Triggers a **smart sync** — diffs live schema vs indexed schema, only re-processes new/changed/removed tables. |
| `/reset` | POST | Full rebuild: wipes all vector store entries for the db, then runs the complete pipeline again. |

#### `history.py`  ·  Blueprint: `chat_history`  ·  Prefix: `/api/chats`

| Route | Method | What it does |
|---|---|---|
| `/` | GET | Lists all conversations for the authenticated user (sorted by last updated). |
| `/` | POST | Creates a new empty conversation. Returns the conversation object. |
| `/<id>` | GET | Returns a conversation and all its messages (including SQL, data, charts for re-render). |
| `/<id>` | PATCH | Renames a conversation title. |
| `/<id>` | DELETE | Deletes a conversation and all its messages (CASCADE). |

#### `settings.py`  ·  Blueprint: `org_mgmt`  ·  Prefix: `/api/org`

| Route | Method | What it does |
|---|---|---|
| `/settings` | GET | Returns the personalisation settings for the authenticated org. |
| `/settings` | POST | Updates org settings (upsert). Allowed keys: `row_limit`, `answer_format`, `custom_instructions`, `rag_chunking_strategy`, `vector_db`, `reranker_model`, `embedding_model`. |

---

### `core/`

#### `orchestrator.py`

The main pipeline controller — the heart of the backend.

Instantiated once at startup in `main.py`. Every chat request calls `Orchestrator.handle()`.

**Pipeline steps (in order):**

| Step | Method call | What happens |
|---|---|---|
| Cache check | `SemanticCache.lookup()` | If a semantically similar query was asked before, return the cached result immediately (skips all steps below). |
| Step 1 | `ClassificationAgent.run()` | Classify as `GREET` or `DB_QUERY`. If `GREET`, go to `GreetAgent` and return early. |
| Step 1.5 | `QueryReformulationAgent.run()` | Rewrite query as a standalone sentence (resolve pronouns, add missing context from history). |
| Step 2 | `QuerySplitterAgent.run()` | Break into 1–3 atomic sub-questions for better schema coverage. |
| Step 3 | `RetrievalAgent.run()` | Triple-search ChromaDB (tables → columns → values) + FK expansion. Returns enriched schema context. |
| Step 4 | `QueryUnderstandingAgent.run()` | Extract intent, entities, metrics, filters, aggregations, complexity. |
| Step 5 | `DBQueryClassifierAgent.run()` | Classify as `SIMPLE_QA` (text answer) or `ANALYSIS` (charts). |
| Step 6 | `SQLGeneratorAgent.run()` | Generate dialect-aware SQL. Can regenerate with critic feedback. |
| Step 7 | `SQLExecutionTool.run()` | Execute SQL against the user's database. Retries up to 3 times with error feedback. |
| Step 7b | `SQLCriticAgent.run()` | Validate SQL result vs intent. Approve or give feedback for regeneration. Up to 2 critic cycles. |
| Step 8a | `SummaryAgent.run()` | (SIMPLE_QA path) Summarise results into a natural-language answer. |
| Step 8b | `PythonRouterAgent.run()` | (ANALYSIS path) Decide `SQL_ONLY` vs `SQL_AND_PYTHON`. |
| Step 9 | `AnalysisAgent.run()` | (SQL_AND_PYTHON) Generate Python/Plotly code, execute it, return HTML charts. |

Progress events are emitted via `on_progress` callback → SSE stream → frontend step indicators.

#### `session_memory.py`

`SessionMemory` dataclass holding all intermediate state for one pipeline run:

- `session_id`, `user_id`, `org_id`, `db_id`, `db_type`, `schema_name`
- `original_query`, `standalone_query`, `sub_queries`
- `retrieved_schemas`, `query_understanding`, `query_category`
- `generated_sql`, `sql_results`, `working_dir`
- `conversation_history` (last 20 messages)

`get_or_create_session()` — returns or creates a session by `session_id` from an in-process dict.  
`append_to_history()` — adds a turn and trims to 20 messages.

#### `query_handler.py`

Legacy helper functions used by older code paths:

- `execute_query(sql, get_conn, release_conn)` — safe SELECT-only SQL execution.
- `handle_simple_qa(query, sql, results, llm)` — summarise results.
- `handle_deep_analysis(query, sql, results, llm)` — generate Python, execute, collect charts.

Main flow now goes through the orchestrator and agents; these are kept for compatibility.

---

### `agents/`

Each agent has a single `run()` method. All share the same pattern: receive context → call LLM via its `llm_calls/` counterpart → parse and return result.

| File | Step | Input | Output |
|---|---|---|---|
| `classification_agent.py` | 1 | query + history | `"GREET"` or `"DB_QUERY"` |
| `greet_agent.py` | 1b | query + history | greeting string |
| `query_reformulator_agent.py` | 1.5 | query + history (last 6 turns) | standalone query string |
| `query_splitter_agent.py` | 2 | standalone query | list of 1–3 sub-queries |
| `retrieval_agent.py` | 3 | sub-queries + org_id + db_id | list of enriched table schema dicts |
| `query_understanding_agent.py` | 4 | query + schemas | understanding dict `{intent, entities, metrics, filters, complexity}` |
| `db_query_classifier_agent.py` | 5 | query + understanding | `"SIMPLE_QA"` or `"ANALYSIS"` |
| `sql_generator_agent.py` | 6 | query + understanding + schemas + db_type + org_settings | SQL string |
| `sql_critic_agent.py` | 7b | query + understanding + schemas + sql + results | `{approved: bool, feedback: str}` |
| `summary_agent.py` | 8a | query + results + understanding + org_settings | answer string |
| `python_router_agent.py` | 8b | query + understanding | `"SQL_ONLY"` or `"SQL_AND_PYTHON"` |
| `analysis_agent.py` | 9 | query + results + working_dir | `{charts: [html_strings], error: str}` |
| `python_critic_agent.py` | 9b | query + code + error | `{approved: bool, feedback: str}` |

#### `agents/llm_calls/`

Each file is a thin wrapper around one LLM API. All follow the same signature:  
`call_*_llm(system_prompt, human_prompt, step_name) -> str`

Every caller also records token usage via `utils.token_tracker.get_token_tracker()`.

| File | LLM Used | Notes |
|---|---|---|
| `open_router_llm.py` | OpenRouter (GPT-5.2) | Blocking + streaming variants. Primary provider. |
| `nvidia_llm.py` | NVIDIA NIM API | Alternative to OpenRouter. |
| `local_gemma.py` | Local Gemma via Ollama | Fully offline / dev use. |
| `classification_agent_llm.py` | OpenRouter | Used by `classification_agent.py` |
| `analysis_agent_llm.py` | OpenRouter | Used by `analysis_agent.py` |
| `db_query_classifier_agent_llm.py` | OpenRouter | Used by `db_query_classifier_agent.py` |
| `greet_agent_llm.py` | OpenRouter | Used by `greet_agent.py` |
| `python_critic_agent_llm.py` | OpenRouter | Used by `python_critic_agent.py` |
| `python_router_agent_llm.py` | OpenRouter | Used by `python_router_agent.py` |
| `query_reformulator_agent_llm.py` | OpenRouter | Used by `query_reformulator_agent.py` |
| `query_splitter_agent_llm.py` | OpenRouter | Used by `query_splitter_agent.py` |
| `query_understanding_agent_llm.py` | OpenRouter | Used by `query_understanding_agent.py` |
| `sql_critic_agent_llm.py` | OpenRouter | Used by `sql_critic_agent.py` |
| `sql_generator_agent_llm.py` | OpenRouter | Used by `sql_generator_agent.py` |
| `summary_agent_llm.py` | OpenRouter | Used by `summary_agent.py` |
| `rag_llm_call.py` | OpenRouter | Shared streaming helper for RAG answer generation |
| `rag_llm_call_org.py` | OpenRouter | RAG helper with org-settings (answer format) injection |

---

### `pipeline/`

Handles database **registration** and **schema metadata extraction**. These run once on registration, then incrementally on smart sync.

#### `connection_manager.py`

Manages per-database `ThreadedConnectionPool` instances, keyed by `db_id`.

- Supports: PostgreSQL (psycopg2), MySQL (mysql-connector-python), Oracle (cx_Oracle), SQLite.
- `register_db(db_id, db_type, host, port, database, ...)` — creates and stores a pool.
- `get_connection(db_id)` — acquires a connection from the pool (retries 10× on exhaustion, falls back to a direct connection).
- `release_connection(db_id, conn)` — returns the connection to the pool.
- `test_connection(...)` — tests credentials without creating a pool.
- `get_db_config(db_id)` — returns stored config dict.

#### `db_registry.py`

Persists all registered databases to a PostgreSQL `registered_databases` table (lives in the main app DB, not the user's DB).

- Encrypts credentials at rest with **Fernet** symmetric encryption. The encryption key comes from `FERNET_KEY` env var or is derived from `JWT_SECRET`.
- `register_db(config)` — inserts a new row, returns `db_id` (UUID).
- `get_db_config(db_id)` — fetches and **decrypts** credentials for a specific DB.
- `list_databases(org_id)` — lists all DBs for an org (credentials excluded).
- `update_sync_status(db_id, status)` — updates `status` column (`syncing`, `synced`, `error`).
- `delete_db(db_id)` — removes the registry row.
- `get_all_databases()` — fetches all rows (used by `main.py` to restore pools on startup).

#### `metadata_pipeline.py`

Orchestrates the full schema sync in a background thread. Called from `api/routes/database.py` after registration.

**`run()` — full pipeline (4 steps):**
1. `discovery.py` — fetch all table names in the target schema.
2. For each table: extract columns, data types, nullable, PKs, FKs, sample rows, and unique values for categorical columns.
3. `description_generator.py` — call the LLM to write descriptions for the table and each column.
4. `services/vector_store.py` — upsert the enriched metadata into ChromaDB (3 collections).
5. `db_registry.update_sync_status(db_id, "synced")` — mark complete.

**`smart_sync()` — incremental pipeline:**
- Fetches live table list from the DB.
- Fetches currently indexed table list from ChromaDB.
- Diffs: new tables → full pipeline; removed tables → delete from vector store; unchanged tables → skip.

`get_sync_status(db_id)` — returns `{status, progress, current_table, total_tables, error}` from an in-memory dict updated during the pipeline run.

#### `discovery.py`

Introspects live databases using dialect-specific SQL against `information_schema`.

- `fetch_available_schemas_direct(config)` — lists schema names using a one-off direct connection (used before a DB is registered, e.g. on the "pick schema" step).
- `fetch_available_schemas(db_id)` — lists schemas for an already-registered DB using its pool.
- `fetch_tables_in_schema(db_id, schema_name)` — lists all base table names in a schema (used by smart sync for the diff).

#### `extractor.py`

`SchemaExtractor` — deep extraction of table metadata from a user's live database.

- Instantiated with `db_id`, `db_type`, `org_id`.
- `extract_full_metadata(schema_name, table_names)` — main entry point. Processes each table in parallel using `ThreadPoolExecutor(max_workers=2)`.

Per table it collects:
- **Columns** — name, data type, nullable, `is_pk`, FK table/column reference.
- **Sample values** — up to 5 non-null values per column (for LLM context).
- **Unique values** — for categorical columns only (≤ 100 distinct values), stores up to 50 values in ChromaDB for value matching (e.g. `status = 'open'`).

Supports: PostgreSQL (full), SQLite (basic), MySQL (stub — `SHOW TABLES`).  
Uses `pipeline.connection_manager` for all DB connections (per-call open/close for thread safety).

#### `description_generator.py`

Calls the LLM to enrich raw schema metadata with human-readable descriptions.

- One LLM call per table — passes all columns in a single prompt.
- Output: updated `description` field on the table and on each column.
- Saves progress to `pipeline/schema_data/{org_id}/{db_id}_desc.json` after each table so a restart doesn't lose work.

---

### `services/`

Shared infrastructure singletons instantiated once in `main.py`.

#### `llm_call.py`

**Primary LLM caller** used by most agents directly.

- `call_llm(system_prompt, human_prompt, step_name, temperature, max_tokens)` — calls OpenRouter with a 5-model **fallback cascade**: tries each model in order, moves to the next on failure.
- Token tracking: calls `utils.token_tracker.get_token_tracker()` and records input/output tokens per step.
- Model cascade: `gpt-oss-20b:free` → `lfm-2.5-1.2b-instruct:free` → `gpt-oss-120b:free` → `glm-4.5-air:free` → `lfm-2.5-1.2b-thinking:free`.

#### `llm_service.py`

High-level `LLMService` class wrapping `llm_call.call_llm()`. Used by legacy code paths.

Methods: `decompose_query()`, `get_query_understanding()`, `classify_query()`, `suggest_visualizations()`, `generate_analysis_code()`, `extract_packages()`, `generate_sql()`, `summarize_results()`.

Also contains helpers: `_parse_json()` (strips markdown fences, parses JSON), `_strip_code_fence()` (removes ` ``` ` blocks).

#### `vector_store.py`

`VectorStore` class wrapping **ChromaDB** (persistent, stored in `./chroma_db`).

Manages three collections:

| Collection | One doc per | Used to find |
|---|---|---|
| `table_metadata` | Table | Relevant tables |
| `column_metadata` | Column | Relevant columns |
| `value_metadata` | Categorical value | Exact value matches (e.g. `status = 'open'`) |

All records include `org_id` and `db_id` metadata for filtered retrieval — no cross-org leakage.

Key methods: `index_schemas()`, `search_relevant_tables/columns/values()`, `get_table_by_name()`, `get_all_indexed_tables()`, `delete_by_org_db()`.

#### `semantic_cache.py`

`SemanticCache` class — avoids re-running the pipeline for semantically identical queries.

**Store path:** query text → ChromaDB (embedding + `message_id` pointer only).  
**Fetch path:** `message_id` → PostgreSQL `chat_messages` (full answer, SQL, data, charts).

- `lookup(query, org_id, db_id)` — embed query → nearest ChromaDB match → check cosine distance ≤ threshold (default 0.12) AND within TTL (default 24h) → fetch full result from PostgreSQL.
- `store(query, message_id, org_id, db_id, query_type)` — index query after a fresh pipeline run.
- `invalidate(org_id, db_id)` — bulk-delete cache entries (called after schema reset).
- `get_stats(org_id, db_id)` — returns hit count, miss count, hit rate, cached entry count.

#### `retriever.py`

`Retriever` class with `retrieve_relevant_schema()`.

- Runs `VectorStore.search_relevant_tables/columns/values()` for each sub-query.
- Merges results, deduplicates tables.
- Enriches each column with `matched_unique_values` (categorical values that appear in the query).
- Expands via **foreign key relationships** — walks the FK graph and fetches related tables.
- Returns a list of enriched table schema dicts ready to be passed to SQL generation.

---

### `tools/`

#### `sql_execution_tool.py`

`SQLExecutionTool.run(sql, get_conn, release_conn)` — executes a SQL query.

- Safety guard: only `SELECT` statements allowed.
- Generic dict conversion via cursor `description` — works across psycopg2, mysql-connector, and sqlite3.
- Returns `List[Dict]`.

#### `csv_writer_tool.py`

`CSVWriterTool.run(results, working_dir, filename)` — writes SQL result rows to a CSV file.

- Used before Python code generation so the LLM can reference an exact file path in the generated script.
- Creates the working directory if it doesn't exist.
- Returns the absolute path string.

#### `code_executor.py`

`CodeExecutor.execute(code, packages, working_dir)` — runs generated Python code in a subprocess.

- `install_missing_modules(packages)` — pip-installs any missing packages first.
- Writes code to `analysis_script.py` inside the working dir.
- Runs it from that directory so relative file paths in the code resolve correctly.
- Returns `(success: bool, message: str, stdout: str)`.

---

### `storage/`

All modules use the connection pool from `storage/schema_manager.py`.

#### `schema_manager.py`

**Main app database connection pool** (points to `DATABASE_URL`).

- `init_db_pool()` — creates a `psycopg2.pool.ThreadedConnectionPool` on startup.
- `get_db_connection()` — acquires a connection from the pool (auto-initialises if needed; falls back to direct connection if pool unavailable).
- `release_db_connection(conn)` — returns connection to pool.
- `SchemaManager` class — legacy introspector for the app's own PostgreSQL schema. Used by older code paths.

#### `schema_setup.py`

**Single source of truth for metadata format and ChromaDB structure.**

- Defines `COLLECTION_TABLES`, `COLLECTION_COLUMNS`, `COLLECTION_VALUES` — the three ChromaDB collection names.
- `make_table_id / make_column_id / make_value_id` — namespaced ChromaDB document IDs in the format `{org_id}__{db_id}__{table}.{column}.{value}` to prevent cross-org collisions.
- `is_categorical(col)` — returns True if a column type is text-like or boolean (eligible for value indexing).
- `validate_table_metadata(tables)` — validates a metadata list before indexing.
- `build_table_metadata() / build_column_metadata()` — factory functions used by the pipeline to create canonical metadata dicts.
- `MAX_CATEGORICAL_DISTINCT = 100` — columns with more than 100 distinct values are not value-indexed.
- `MAX_UNIQUE_VALUES_STORED = 50` — at most 50 values stored per categorical column.

#### `chat_store.py`

PostgreSQL tables `chat_conversations` and `chat_messages`.

**Conversations table** — one row per chat thread:
`conversation_id`, `org_id`, `user_id`, `db_id`, `title`, `created_at`, `updated_at`

**Messages table** — one row per turn:
`message_id`, `conversation_id`, `role`, `content`, `sql`, `query_type`, `understanding` (JSONB), `data` (JSONB), `charts` (JSONB), `is_error`, `created_at`

JSONB columns store the full SQL result rows, understanding dict, and Plotly HTML chart strings so conversations can be **re-rendered exactly** when reopened.

Functions: `ensure_chat_tables()`, `create_conversation()`, `list_conversations()`, `get_conversation()`, `rename_conversation()`, `delete_conversation()`, `add_message()`, `list_messages()`.

#### `org_store.py`

PostgreSQL table `organization_settings`.

Columns: `org_id` (PK), `settings` (JSONB), `updated_at`.

Supported settings keys:

| Key | Type | Purpose |
|---|---|---|
| `row_limit` | int \| null | Cap SELECT results at N rows |
| `answer_format` | `"bullets"` \| `"paragraph"` \| `"table"` | LLM answer style |
| `custom_instructions` | str \| null | Injected into every LLM prompt |
| `rag_chunking_strategy` | str | KB chunking method (used by KB component) |
| `vector_db` | str | ChromaDB / Qdrant / Milvus selection |
| `reranker_model` | str | BGE or Jina reranker |
| `embedding_model` | str | MiniLM / BGE-large / Nomic |

Functions: `ensure_org_tables()`, `get_org_settings(org_id)`, `update_org_settings(org_id, settings)`.

---

### `auth/`

#### `routes.py`

JWT-based stateless authentication.

**Blueprint:** `auth_blueprint` — registered at `/api/auth`.

| Route | What it does |
|---|---|
| `POST /signup` | Validates input, hashes password (bcrypt), auto-generates `org_id` as `{slug}-{6hex}`, inserts user row, returns JWT. |
| `POST /login` | Looks up user by email, verifies password hash, returns JWT. |
| `GET /me` | Decodes the Bearer token and returns user profile from payload. |

**`require_auth` decorator** — used on all protected routes. Reads `Authorization: Bearer <token>`, decodes it, and populates `flask.g.user_id` and `flask.g.org_id` for use inside route handlers.

Token payload: `user_id`, `email`, `org_id`, `org_name`, `name`, `exp` (30 days), `iat`.

---

### `utils/`

#### `logger.py`

Configures and exports the app-wide `logger` instance.

- **Console handler** — INFO level and above.
- **Rotating file handler** — DEBUG level; writes to `app.log`; max 10 MB per file; 5 backup files.
- Forces UTF-8 on `stdout`/`stderr` for Windows emoji support in terminals.
- Logger name: `"ai_chatbot"`.

#### `token_tracker.py`

`TokenTracker` context manager for tracking LLM token costs per pipeline run.

- Used as `with TokenTracker(session_id, query) as tracker:` in `core/orchestrator.py`.
- `add_step(step_name, input_tokens, output_tokens, model)` — called by each `llm_calls/` file after every LLM response.
- `save()` — writes a JSON trace file to `token_traces/{session_id}_{timestamp}.json` with full step breakdown.
- `get_token_tracker()` — thread-local getter so LLM callers don't need to pass the tracker explicitly.

---

## Request Flow Diagram

```
Client
  │
  │  POST /query/stream  (JWT in Authorization header)
  ▼
api/routes/chat.py
  ├── @require_auth  →  decodes JWT, sets g.user_id, g.org_id
  ├── Hydrates conversation history from storage/chat_store.py
  ├── Persists user message to chat_store.py
  └── Spawns worker thread
          │
          │  on_progress(evt) → SSE "progress" events → Client
          ▼
core/orchestrator.py
  ├── services/semantic_cache.py  →  cache hit? return immediately
  ├── agents/classification_agent.py
  ├── agents/query_reformulator_agent.py
  ├── agents/query_splitter_agent.py
  ├── agents/retrieval_agent.py  →  services/vector_store.py
  ├── agents/query_understanding_agent.py
  ├── agents/db_query_classifier_agent.py
  ├── agents/sql_generator_agent.py
  ├── tools/sql_execution_tool.py  →  User's registered database
  ├── agents/sql_critic_agent.py
  └── agents/summary_agent.py  (or analysis_agent.py + tools/code_executor.py)
          │
          │  result dict
          ▼
api/routes/chat.py
  ├── storage/chat_store.py  →  persist assistant message
  ├── services/semantic_cache.py  →  index query for future hits
  └── SSE "final" event  →  Client
```
