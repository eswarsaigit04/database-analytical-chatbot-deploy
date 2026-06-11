from dataclasses import dataclass, field
from typing import List, Dict, Optional

@dataclass
class SessionMemory:
    """
    Holds all intermediate state for a single user session / conversation turn.
    Passed through every agent in the pipeline.
    """
    session_id: str
    user_id: str
    org_id: str
    db_id: str
    db_type: str           # postgresql | mysql | oracledb | sqlite
    schema_name: str

    # Populated during pipeline execution
    original_query: str = ""
    standalone_query: str = ""
    sub_queries: List[str] = field(default_factory=list)
    retrieved_schemas: List[Dict] = field(default_factory=list)
    query_understanding: Dict = field(default_factory=dict)
    query_category: str = ""       # SIMPLE_QA | ANALYSIS
    analysis_mode: str = ""        # SQL_ONLY | SQL_AND_PYTHON
    generated_sql: str = ""
    sql_results: List[Dict] = field(default_factory=list)
    csv_path: str = ""
    working_dir: str = ""
    error: Optional[str] = None

    # DB server context — fetched once per session (version, collation, sql_mode, timezone)
    db_context: Dict = field(default_factory=dict)

    # Multi-turn conversation history: [{role: "user"|"assistant", content: "..."}]
    conversation_history: List[Dict] = field(default_factory=list)


# ---------------------------------------------------------------------------
# In-process session store (keyed by session_id)
# ---------------------------------------------------------------------------
_sessions: Dict[str, SessionMemory] = {}


def get_or_create_session(
    session_id: str,
    user_id: str,
    org_id: str,
    db_id: str,
    db_type: str,
    schema_name: str
) -> SessionMemory:
    """
    Returns the existing session if found, otherwise creates a new one.
    """
    if session_id not in _sessions:
        _sessions[session_id] = SessionMemory(
            session_id=session_id,
            user_id=user_id,
            org_id=org_id,
            db_id=db_id,
            db_type=db_type,
            schema_name=schema_name
        )
    return _sessions[session_id]


def append_to_history(memory: SessionMemory, role: str, content: str) -> None:
    """
    Appends a turn to conversation_history. Keeps the last 20 messages (10 turns).
    """
    memory.conversation_history.append({"role": role, "content": str(content)})
    if len(memory.conversation_history) > 20:
        memory.conversation_history = memory.conversation_history[-20:]


def reset_session(session_id: str) -> None:
    """Remove a session from the store."""
    _sessions.pop(session_id, None)
