import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from utils.logger import logger
from core.session_memory import get_or_create_session, append_to_history, SessionMemory
from services.vector_store import VectorStore
from storage.org_store import get_org_settings
from services.semantic_cache import SemanticCache

from agents.classification_agent import ClassificationAgent
from agents.greet_agent import GreetAgent
from agents.query_reformulator_agent import QueryReformulationAgent
from agents.query_splitter_agent import QuerySplitterAgent
from agents.retrieval_agent import RetrievalAgent
from agents.query_understanding_agent import QueryUnderstandingAgent
from agents.db_query_classifier_agent import DBQueryClassifierAgent
from agents.sql_generator_agent import SQLGeneratorAgent
from agents.sql_critic_agent import SQLCriticAgent
from agents.summary_agent import SummaryAgent
from agents.python_router_agent import PythonRouterAgent
from agents.analysis_agent import AnalysisAgent
from agents.follow_up_agent import FollowUpAgent
from agents.response_types.clarification_response_agent import ClarificationResponseAgent
from tools.sql_execution_tool import SQLExecutionTool

from utils.token_tracker import TokenTracker

class Orchestrator:
    """
    Main pipeline orchestrator. Wires all agents together in sequence.
    """

    def __init__(self, get_conn, release_conn):
        """
        Args:
            get_conn: Callable that returns a DB connection from the pool.
            release_conn: Callable that returns a connection back to the pool.
        """
        self.get_conn = get_conn
        self.release_conn = release_conn

        # Shared vector store
        self.vector_store = VectorStore()

        # Semantic cache (query-level, cosine similarity)
        self.cache = SemanticCache()

        # Instantiate all agents
        self.classifier       = ClassificationAgent()
        self.greeter          = GreetAgent()
        self.reformulator     = QueryReformulationAgent()
        self.splitter         = QuerySplitterAgent()
        self.retriever        = RetrievalAgent(self.vector_store)
        self.understander     = QueryUnderstandingAgent()
        self.db_classifier    = DBQueryClassifierAgent()
        self.sql_generator    = SQLGeneratorAgent()
        self.sql_critic       = SQLCriticAgent()
        self.summarizer       = SummaryAgent()
        self.python_router    = PythonRouterAgent()
        self.analyst          = AnalysisAgent()
        self.follow_up_agent  = FollowUpAgent()
        self.clarifier        = ClarificationResponseAgent()

        # Tools
        self.sql_tool         = SQLExecutionTool()

    # --------------------------------------------------------------------------
    # Main entry point
    # --------------------------------------------------------------------------

    def handle(
        self,
        query: str,
        user_id: str,
        org_id: str,
        db_id: str,
        db_type: str,
        schema_name: str,
        session_id: str,
        get_conn=None,
        release_conn=None,
        on_progress=None,
    ) -> dict:
        """
        Processes a single user message through the full agent pipeline.
        """
        with TokenTracker(session_id=session_id, query=query) as tracker:
            try:
                # Resolve which connection pool to use for this request
                _get_conn     = get_conn     or self.get_conn
                _release_conn = release_conn or self.release_conn

                # ------------------------------------------------------------------
                # Fetch org-level personalization settings (cached if possible)
                # ------------------------------------------------------------------
                try:
                    org_settings = get_org_settings(org_id) or {}
                except Exception as _e:
                    logger.warning(f"Orchestrator: could not fetch org_settings for {org_id}: {_e}")
                    org_settings = {}
                logger.info(f"Orchestrator | org_settings for {org_id}: {org_settings}")

                # ------------------------------------------------------------------
                # SEMANTIC CACHE LOOKUP — fast path before any agent runs
                # ------------------------------------------------------------------
                try:
                    cached_result = self.cache.lookup(query, org_id, db_id)
                    if cached_result is not None:
                        logger.info(
                            f"Orchestrator | Semantic cache HIT for query='{query[:60]}'"
                        )
                        tracker.save()
                        return {**cached_result, "cache_hit": True}
                except Exception as _ce:
                    logger.warning(f"Orchestrator: cache lookup failed (will proceed normally): {_ce}")

                import time
                start_time = time.time()
                execution_steps = []

                # Progress emitter (no-op if no callback supplied)
                def _emit(step: str, label: str, status: str = "start", **extra):
                    elapsed_time = time.time() - start_time
                    evt_data = {
                        "step": step,
                        "label": label,
                        "status": status,
                        "elapsed": elapsed_time,
                        **extra
                    }
                    
                    # Find if this step already exists in execution_steps to update in-place
                    idx = -1
                    for i, s in enumerate(execution_steps):
                        if s.get("step") == step:
                            idx = i
                            break
                            
                    if idx >= 0:
                        execution_steps[idx] = evt_data
                    else:
                        execution_steps.append(evt_data)
                        
                    if on_progress is None:
                        return
                    try:
                        on_progress({"step": step, "label": label, "status": status, "elapsed": elapsed_time, **extra})
                    except Exception as _e:
                        logger.warning(f"on_progress callback failed: {_e}")

                # ------------------------------------------------------------------
                # Initialize / retrieve session memory
                # ------------------------------------------------------------------
                mem: SessionMemory = get_or_create_session(
                    session_id=session_id,
                    user_id=user_id,
                    org_id=org_id,
                    db_id=db_id,
                    db_type=db_type,
                    schema_name=schema_name
                )
                mem.original_query = query

                # Fetch DB context once per session (version, collation, sql_mode, timezone)
                if not mem.db_context:
                    try:
                        from pipeline.connection_manager import fetch_db_context
                        mem.db_context = fetch_db_context(db_id)
                        logger.info(
                            f"Orchestrator | DB context: ver={mem.db_context.get('version','')[:50]} "
                            f"col={mem.db_context.get('collation','')} "
                            f"mode={mem.db_context.get('sql_mode','')[:40]}"
                        )
                    except Exception as _ve:
                        logger.warning(f"Orchestrator: fetch_db_context failed (non-fatal): {_ve}")

                # ---------------------------------------------------------------
                # STEP 1: Classification — Greet vs DB Query
                # ---------------------------------------------------------------
                _emit("classify", "Understanding your question", "start")
                intent = self.classifier.run(query, mem.conversation_history)
                logger.info(f"Orchestrator | Step 1 | Intent: {intent}")
                _emit("classify", "Understanding your question", "done", intent=intent)

                if intent == "GREET":
                    _emit("greet", "Writing reply", "start")
                    answer = self.greeter.run(query, mem.conversation_history)
                    append_to_history(mem, "user", query)
                    append_to_history(mem, "assistant", answer)
                    _emit("greet", "Writing reply", "done")

                    # Save trace before returning
                    tracker.save()
                    duration = time.time() - start_time
                    return {"answer": answer, "query_type": "GREET", "steps": execution_steps, "duration": duration}

                if intent == "EXPLAIN":
                    _emit("explain", "Explaining concept", "start")
                    retrieved_schemas = []
                    try:
                        mem.sub_queries = [query]
                        retrieved_schemas = self.retriever.run(
                            sub_queries=mem.sub_queries,
                            query=query,
                            org_id=org_id,
                            db_id=db_id
                        )
                    except Exception as _re:
                        logger.warning(f"Orchestrator | Explanation retrieval failed (non-fatal): {_re}")

                    answer = self.summarizer.explainer.run(
                        query=query,
                        retrieved_schemas=retrieved_schemas
                    )

                    append_to_history(mem, "user", query)
                    append_to_history(mem, "assistant", answer)
                    _emit("explain", "Explaining concept", "done")

                    tracker.save()
                    duration = time.time() - start_time
                    return {
                        "answer": answer,
                        "query_type": "EXPLAIN",
                        "steps": execution_steps,
                        "duration": duration,
                        "follow_up_questions": []
                      }

                if intent == "CLARIFY":
                    _emit("clarify", "Requesting clarification", "start")
                    retrieved_schemas = []
                    try:
                        mem.sub_queries = [query]
                        retrieved_schemas = self.retriever.run(
                            sub_queries=mem.sub_queries,
                            query=query,
                            org_id=org_id,
                            db_id=db_id
                        )
                    except Exception as _re:
                        logger.warning(f"Orchestrator | Clarification retrieval failed (non-fatal): {_re}")

                    answer = self.clarifier.run(
                        query=query,
                        retrieved_schemas=retrieved_schemas,
                        reason="The request is ambiguous, incomplete, or can be interpreted in multiple ways"
                    )

                    append_to_history(mem, "user", query)
                    append_to_history(mem, "assistant", answer)
                    _emit("clarify", "Requesting clarification", "done")

                    tracker.save()
                    duration = time.time() - start_time
                    return {
                        "answer": answer,
                        "query_type": "CLARIFICATION",
                        "steps": execution_steps,
                        "duration": duration,
                        "follow_up_questions": []
                    }

                if intent == "OUT_OF_SCOPE":
                    answer = (
                        "I'm a database analytics assistant — I can only help with "
                        "questions about your data, tables, reports, and SQL queries. "
                        "Please ask something related to your connected database."
                    )
                    append_to_history(mem, "user", query)
                    append_to_history(mem, "assistant", answer)
                    _emit("out_of_scope", "Out of scope", "done")
                    duration = time.time() - start_time
                    tracker.save()
                    return {"answer": answer, "query_type": "OUT_OF_SCOPE", "steps": execution_steps, "duration": duration}

                # ---------------------------------------------------------------
                # STEP 1.5: Query Reformulation
                # ---------------------------------------------------------------
                _emit("reformulate", "Refining query context", "start")
                mem.standalone_query = self.reformulator.run(query, mem.conversation_history)
                logger.info(f"Orchestrator | Step 1.5 | Standalone Query: {mem.standalone_query}")
                _emit("reformulate", "Refining query context", "done")

                # ---------------------------------------------------------------
                # STEP 2: Query Splitting
                # ---------------------------------------------------------------
                _emit("split", "Breaking into sub-questions", "start")
                mem.sub_queries = self.splitter.run(mem.standalone_query)
                logger.info(f"Orchestrator | Step 2 | Sub-queries: {mem.sub_queries}")
                _emit("split", "Breaking into sub-questions", "done", count=len(mem.sub_queries or []))

                # ---------------------------------------------------------------
                # STEP 3: Retrieval (Triple Search + FK Expansion + Dedup)
                # ---------------------------------------------------------------
                _emit("retrieve", "Finding relevant tables", "start")
                mem.retrieved_schemas = self.retriever.run(
                    sub_queries=mem.sub_queries,
                    query=mem.standalone_query,
                    org_id=org_id,
                    db_id=db_id
                )
                logger.info(f"Orchestrator | Step 3 | Retrieved {len(mem.retrieved_schemas)} tables")
                _emit("retrieve", "Finding relevant tables", "done", tables=len(mem.retrieved_schemas or []))

                if not mem.retrieved_schemas:
                    answer = (
                        "I couldn't find any relevant tables for your question. "
                        "Please make sure the database schema is synced, or try rephrasing your query."
                    )
                    append_to_history(mem, "user", query)
                    append_to_history(mem, "assistant", answer)
                    tracker.save()
                    return {"answer": answer, "query_type": "NO_SCHEMA"}

                # ---------------------------------------------------------------
                # STEP 4: Query Understanding
                # ---------------------------------------------------------------
                _emit("understand", "Analyzing query semantics", "start")
                mem.query_understanding = self.understander.run(
                    query=mem.standalone_query,
                    retrieved_schemas=mem.retrieved_schemas
                )
                logger.info(f"Orchestrator | Step 4 | Understanding: {mem.query_understanding}")
                _emit("understand", "Analyzing query semantics", "done")

                # ---------------------------------------------------------------
                # STEP 4.5: Clarification Verification (Ambiguity / Missing Columns / Schema Mismatch)
                # ---------------------------------------------------------------
                is_ambiguous = self._is_query_ambiguous(query, mem.query_understanding)
                is_time_unsupported = self._is_time_trend_unsupported(query, mem.retrieved_schemas) or (
                    bool(mem.standalone_query) and self._is_time_trend_unsupported(mem.standalone_query, mem.retrieved_schemas)
                )

                mismatch_info = self._check_schema_mismatch(mem.standalone_query or query, mem.retrieved_schemas)
                is_mismatched = mismatch_info.get("mismatched", False)

                if is_ambiguous or is_time_unsupported or is_mismatched:
                    _emit("clarify", "Requesting clarification", "start")
                    if is_mismatched:
                        reason = mismatch_info.get("reason", "The request asks for columns or metrics not present in the database.")
                    elif is_ambiguous:
                        reason = "Ambiguous or incomplete query"
                    else:
                        reason = "Database lacks date/time columns to plot trends over time"
                    
                    answer = self.clarifier.run(
                        query=query,
                        retrieved_schemas=mem.retrieved_schemas,
                        reason=reason
                    )
                    
                    append_to_history(mem, "user", query)
                    append_to_history(mem, "assistant", answer)
                    _emit("clarify", "Requesting clarification", "done")

                    tracker.save()
                    duration = time.time() - start_time
                    return {
                        "answer": answer,
                        "query_type": "CLARIFICATION",
                        "steps": execution_steps,
                        "duration": duration,
                        "follow_up_questions": []
                    }

                # ---------------------------------------------------------------
                # STEP 5: DB Query Classification — SIMPLE_QA vs ANALYSIS
                # ---------------------------------------------------------------
                _emit("categorize", "Planning approach", "start")
                mem.query_category = self.db_classifier.run(mem.standalone_query, mem.query_understanding)
                logger.info(f"Orchestrator | Step 5 | Category: {mem.query_category}")
                _emit("categorize", "Planning approach", "done", category=mem.query_category)

                # ---------------------------------------------------------------
                # STEP 6 & 7: SQL Generation, Execution, and Critic Validation
                # ---------------------------------------------------------------
                MAX_CRITIC_ATTEMPTS = 2
                MAX_EXEC_RETRIES    = 3

                sql_error      = None
                critic_feedback = None
                critic_approved = False
                mem.generated_sql = ""

                _emit("sql", "Generating SQL", "start")
                for critic_attempt in range(MAX_CRITIC_ATTEMPTS):
                    logger.info(
                        f"Orchestrator | Step 6 | SQL Critic Loop | "
                        f"Attempt {critic_attempt + 1}/{MAX_CRITIC_ATTEMPTS}"
                    )

                    # ----- Inner loop: generate + execute (retry on exec error) -----
                    sql_error = None
                    for attempt in range(MAX_EXEC_RETRIES):
                        logger.info(
                            f"Orchestrator | SQL Generation | "
                            f"Critic={critic_attempt + 1} Exec={attempt + 1}"
                        )

                        feedback_for_gen = sql_error if attempt > 0 else (
                            critic_feedback if critic_attempt > 0 else None
                        )
                        has_prior_sql = (attempt > 0) or (critic_attempt > 0)

                        mem.generated_sql = self.sql_generator.run(
                            query=mem.standalone_query,
                            understanding=mem.query_understanding,
                            retrieved_schemas=mem.retrieved_schemas,
                            db_type=db_type,
                            schema_name=schema_name,
                            db_context=mem.db_context,
                            previous_sql=mem.generated_sql if has_prior_sql else None,
                            error=feedback_for_gen,
                            org_settings=org_settings,
                        )
                        logger.info(
                            f"Orchestrator | SQL generated ({len(mem.generated_sql)} chars)"
                        )

                        _emit("execute", "Running query on database", "start",
                              attempt=attempt + 1, critic_attempt=critic_attempt + 1)
                        try:
                            mem.sql_results = self.sql_tool.run(
                                sql=mem.generated_sql,
                                get_conn=_get_conn,
                                release_conn=_release_conn,
                            )
                            logger.info(
                                f"Orchestrator | Step 7 | SQL returned {len(mem.sql_results)} rows"
                            )
                            sql_error = None
                            _emit("execute", "Running query on database", "done",
                                  rows=len(mem.sql_results or []), sql=mem.generated_sql)
                            break  # exec succeeded
                        except Exception as e:
                            sql_error = str(e)
                            logger.warning(
                                f"Orchestrator | SQL execution failed (exec attempt "
                                f"{attempt + 1}): {sql_error}"
                            )
                            _emit("execute", "Retrying — fixing SQL error", "retry",
                                  error=sql_error[:200])

                    if sql_error:
                        raise Exception(
                            f"SQL execution failed after {MAX_EXEC_RETRIES} attempts. "
                            f"Last error: {sql_error}"
                        )

                    # ----- Critic validation -----
                    _emit("critic", "Validating results", "start")
                    verdict = self.sql_critic.run(
                        query=mem.standalone_query,
                        understanding=mem.query_understanding,
                        retrieved_schemas=mem.retrieved_schemas,
                        generated_sql=mem.generated_sql,
                        sql_results=mem.sql_results,
                    )
                    if verdict.get("approved"):
                        logger.info(
                            f"Orchestrator | SQL Critic APPROVED on attempt {critic_attempt + 1}"
                        )
                        critic_approved = True
                        _emit("critic", "Validating results", "done", approved=True)
                        break

                    critic_feedback = verdict.get("feedback") or "SQL did not satisfy the user query."
                    logger.warning(
                        f"Orchestrator | SQL Critic REJECTED (attempt {critic_attempt + 1}): "
                        f"{critic_feedback[:200]}"
                    )
                    _emit("critic", "Refining SQL based on feedback", "retry")

                if not critic_approved:
                    logger.warning(
                        "Orchestrator | SQL Critic did not approve within max attempts; "
                        "proceeding with last generated SQL & results."
                    )
                    _emit("critic", "Proceeding with best attempt", "done", approved=False)
                _emit("sql", "SQL ready", "done", sql=mem.generated_sql)

                # ---------------------------------------------------------------
                # STEP 8: Route to SIMPLE_QA or ANALYSIS path
                # ---------------------------------------------------------------
                if mem.query_category == "SIMPLE_QA":
                    res = self._simple_qa_path(query, mem, on_progress=on_progress, org_settings=org_settings, emit=_emit)
                else:
                    res = self._analysis_path(query, session_id, mem, on_progress=on_progress, org_settings=org_settings, emit=_emit)

                # Save trace before success return
                tracker.save()
                # NOTE: cache.store() is called from main.py after
                # cs_add_message returns the message_id (single source of truth).
                duration = time.time() - start_time
                return {
                    **res,
                    "steps": execution_steps,
                    "duration": duration,
                    "cache_hit": False
                }

            except Exception as e:
                logger.error(f"Orchestrator: Pipeline error — {e}")
                logger.error(traceback.format_exc())
                mem.error = str(e)

                # Save trace even on error
                tracker.save()

                duration = time.time() - start_time
                return {
                    "answer": f"An error occurred while processing your query: {str(e)}",
                    "sql": getattr(mem, "generated_sql", None),
                    "query_type": "ERROR",
                    "error": str(e),
                    "steps": execution_steps,
                    "duration": duration,
                }

    # --------------------------------------------------------------------------
    # SIMPLE QA Path
    # --------------------------------------------------------------------------

    def _is_time_trend_unsupported(self, query: str, retrieved_schemas: list) -> bool:
        q_lower = query.lower()
        time_keywords = {
            "over time", "trend", "monthly", "weekly", "yearly", "daily",
            "by year", "by month", "by day", "by week", "timeline", "chronological"
        }
        has_time_request = any(kw in q_lower for kw in time_keywords)
        if not has_time_request:
            return False
            
        time_types = {"date", "timestamp", "datetime", "time", "timestamp with time zone", "timestamp without time zone"}
        time_name_keywords = {"date", "time", "year", "month", "day", "hour", "created", "updated", "timestamp"}
        
        for table in retrieved_schemas or []:
            for col in table.get("columns", []):
                col_type = col.get("type", "").lower()
                col_name = col.get("name", "").lower()
                if any(t in col_type for t in time_types):
                    return False
                if any(kw in col_name for kw in time_name_keywords):
                    return False
                    
        return True

    def _is_query_ambiguous(self, query: str, understanding: dict) -> bool:
        words = query.strip().split()
        if len(words) <= 2:
            vague_words = {"show", "display", "performance", "details", "metrics", "data", "stats", "calculate", "analyze", "list"}
            if all(w.lower().rstrip("?,.!") in vague_words for w in words):
                return True
        
        intent = understanding.get("intent", "").lower()
        if not understanding.get("metrics") and not understanding.get("filters"):
            if any(phrase in intent for phrase in ["show performance", "retrieve details", "analyze data", "general request"]):
                return True
                
        return False

    def _check_schema_mismatch(self, query: str, retrieved_schemas: list) -> dict:
        """
        Checks if the query asks for tables, columns, or metrics that are completely missing
        from the retrieved schema, and identifies alternative suggestions if possible.
        """
        try:
            from agents.llm_calls.llm_config import QUERY_UNDERSTANDING_AGENT_MODEL
            from agents.llm_calls.global_llm_call import call_global_llm
            import json

            schema_brief = []
            for table in retrieved_schemas or []:
                entry = {
                    "table_name": table.get("table_name"),
                    "columns": [
                        {"name": c.get("name"), "type": c.get("type"), "description": c.get("description")}
                        for c in table.get("columns", [])
                    ]
                }
                schema_brief.append(entry)
            schema_context = json.dumps(schema_brief, indent=2, default=str)

            system_prompt = (
                "You are an expert database schema matching assistant.\n"
                "Compare the user's database query against the provided schema metadata.\n\n"
                "Determine if there is a fundamental mismatch where the query asks for specific columns, tables, or concepts "
                "that DO NOT exist in the schema (e.g. asking for 'country' when only 'location' or 'city' exists, "
                "or asking for 'ratings' when no ratings/score column exists).\n\n"
                "Rules:\n"
                "1. If there is a clear mismatch (missing column/metric/table), set 'mismatched' to true and explain the mismatch "
                "and what alternative exists in the schema in 'reason' (e.g., 'The query asks for country, but the database only has a location column').\n"
                "2. If the query aligns with the schema, or only has minor naming variations that a standard SQL generator can easily handle "
                "(e.g., 'user name' matching 'username', 'revenue' matching 'sales'), set 'mismatched' to false and 'reason' to empty.\n\n"
                "Return ONLY a JSON object of this format:\n"
                "{\n"
                "  \"mismatched\": true or false,\n"
                "  \"reason\": \"explanation of mismatch and alternatives\"\n"
                "}"
            )

            human_prompt = (
                f"User Query: {query}\n\n"
                f"Database Schema:\n{schema_context}"
            )

            raw_res, _ = call_global_llm(
                model_name=QUERY_UNDERSTANDING_AGENT_MODEL,
                system_prompt=system_prompt,
                human_prompt=human_prompt,
                step_name="Schema Mismatch Verification"
            )

            raw = raw_res.strip()
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()

            return json.loads(raw)
        except Exception as e:
            logger.warning(f"Orchestrator | _check_schema_mismatch failed: {e}")
            return {"mismatched": False, "reason": ""}

    def _simple_qa_path(self, query: str, mem: SessionMemory, on_progress=None, org_settings=None, emit=None) -> dict:
        """Generates a natural-language summary of SQL results."""
        if emit:
            emit("summarize", "Writing answer", "start")
        elif on_progress:
            try: on_progress({"step": "summarize", "label": "Writing answer", "status": "start"})
            except Exception: pass

        # Run SummaryAgent and FollowUpAgent concurrently
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_summary = pool.submit(
                self.summarizer.run,
                query=mem.standalone_query,
                sql_results=mem.sql_results,
                understanding=mem.query_understanding,
                org_settings=org_settings or {},
                query_type="SIMPLE_QA",
                analysis_mode="SQL_ONLY",
                has_charts=False,
                retrieved_schemas=mem.retrieved_schemas,
                original_query=query,
            )
            f_follow_ups = pool.submit(
                self.follow_up_agent.run,
                query=mem.standalone_query,
                understanding=mem.query_understanding,
                retrieved_schemas=mem.retrieved_schemas,
                sql_results=mem.sql_results,
            )

        answer, markdown_type = f_summary.result()
        try:
            follow_up_questions = f_follow_ups.result()
        except Exception as _fe:
            logger.warning(f"Orchestrator | FollowUpAgent failed (non-fatal): {_fe}")
            follow_up_questions = []

        append_to_history(mem, "user", query)
        append_to_history(mem, "assistant", answer)
        if emit:
            emit("summarize", "Writing answer", "done")
        elif on_progress:
            try: on_progress({"step": "summarize", "label": "Writing answer", "status": "done"})
            except Exception: pass

        return {
            "answer": answer,
            "markdown_type": markdown_type,
            "sql": mem.generated_sql,
            "data": mem.sql_results,
            "query_type": "SIMPLE_QA",
            "understanding": mem.query_understanding,
            "visualizations": [],
            "follow_up_questions": follow_up_questions,
        }

    # --------------------------------------------------------------------------
    # ANALYSIS Path
    # --------------------------------------------------------------------------

    def _analysis_path(self, query: str, session_id: str, mem: SessionMemory, on_progress=None, org_settings=None, emit=None) -> dict:
        """Routes to SQL-only or SQL+Python analysis."""
        org_settings = org_settings or {}

        def _emit(step, label, status="start", **extra):
            if emit:
                emit(step, label, status, **extra)
            elif on_progress:
                try: on_progress({"step": step, "label": label, "status": status, **extra})
                except Exception: pass

        # Decide analysis mode
        mem.analysis_mode = self.python_router.run(mem.standalone_query, mem.query_understanding)
        logger.info(f"Orchestrator | Analysis Mode: {mem.analysis_mode}")

        # Set query-scoped working directory to preserve history
        query_id = uuid.uuid4().hex[:8]
        working_dir = str(Path("user_data") / session_id / query_id)
        mem.working_dir = working_dir

        if mem.analysis_mode == "SQL_AND_PYTHON":
            # Generate Python code + visualizations
            _emit("analyze", "Running analysis & building charts", "start")
            analysis_result = self.analyst.run(
                query=mem.standalone_query,
                sql_results=mem.sql_results,
                working_dir=working_dir
            )
            _emit("analyze", "Running analysis & building charts", "done",
                  charts=len(analysis_result.get("charts", []) or []),
                  code=analysis_result.get("code"))

            _emit("summarize", "Writing answer", "start")
            charts = analysis_result.get("charts", []) or []

            # Run SummaryAgent and FollowUpAgent concurrently
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_summary = pool.submit(
                    self.summarizer.run,
                    query=mem.standalone_query,
                    sql_results=mem.sql_results,
                    understanding=mem.query_understanding,
                    org_settings=org_settings,
                    query_type="ANALYSIS",
                    analysis_mode="SQL_AND_PYTHON",
                    has_charts=len(charts) > 0,
                    retrieved_schemas=mem.retrieved_schemas,
                    original_query=query,
                )
                f_follow_ups = pool.submit(
                    self.follow_up_agent.run,
                    query=mem.standalone_query,
                    understanding=mem.query_understanding,
                    retrieved_schemas=mem.retrieved_schemas,
                    sql_results=mem.sql_results,
                )

            answer, markdown_type = f_summary.result()
            try:
                follow_up_questions = f_follow_ups.result()
            except Exception as _fe:
                logger.warning(f"Orchestrator | FollowUpAgent failed (non-fatal): {_fe}")
                follow_up_questions = []

            _emit("summarize", "Writing answer", "done")
            append_to_history(mem, "user", query)
            append_to_history(mem, "assistant", answer)

            return {
                "answer": answer,
                "markdown_type": markdown_type,
                "sql": mem.generated_sql,
                "data": mem.sql_results,
                "query_type": "ANALYSIS",
                "analysis_mode": "SQL_AND_PYTHON",
                "understanding": mem.query_understanding,
                "visualizations": charts,
                "analysis_error": analysis_result.get("error"),
                "follow_up_questions": follow_up_questions,
            }

        else:  # SQL_ONLY analysis
            _emit("summarize", "Writing answer", "start")

            # Run SummaryAgent and FollowUpAgent concurrently
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_summary = pool.submit(
                    self.summarizer.run,
                    query=mem.standalone_query,
                    sql_results=mem.sql_results,
                    understanding=mem.query_understanding,
                    org_settings=org_settings,
                    query_type="ANALYSIS",
                    analysis_mode="SQL_ONLY",
                    has_charts=False,
                    retrieved_schemas=mem.retrieved_schemas,
                    original_query=query,
                )
                f_follow_ups = pool.submit(
                    self.follow_up_agent.run,
                    query=mem.standalone_query,
                    understanding=mem.query_understanding,
                    retrieved_schemas=mem.retrieved_schemas,
                    sql_results=mem.sql_results,
                )

            answer, markdown_type = f_summary.result()
            try:
                follow_up_questions = f_follow_ups.result()
            except Exception as _fe:
                logger.warning(f"Orchestrator | FollowUpAgent failed (non-fatal): {_fe}")
                follow_up_questions = []

            _emit("summarize", "Writing answer", "done")
            append_to_history(mem, "user", query)
            append_to_history(mem, "assistant", answer)

            return {
                "answer": answer,
                "markdown_type": markdown_type,
                "sql": mem.generated_sql,
                "data": mem.sql_results,
                "query_type": "ANALYSIS",
                "analysis_mode": "SQL_ONLY",
                "understanding": mem.query_understanding,
                "visualizations": [],
                "follow_up_questions": follow_up_questions,
            }
