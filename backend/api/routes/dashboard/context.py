"""
dashboard/context.py
====================
Shared mutable state for the dashboard package.

All modules that need access to the injected singletons import this module
and read from it directly. init_dashboard_routes() (in __init__.py) writes
to this module so every consumer sees the updated values at call time.
"""

import threading
from typing import Dict

# Injected at startup via init_dashboard_routes()
_vector_store        = None
_cm_get_connection   = None
_cm_release_connection = None

# Per-(org_id, db_id) generation locks — prevent concurrent LLM calls
_generation_locks:        Dict[str, threading.Lock] = {}
_generation_locks_mutex = threading.Lock()

# Rate-limit live-refresh: last refresh timestamp per "org_id:db_id"
_live_refresh_last:   Dict[str, float] = {}
_LIVE_REFRESH_MIN_GAP = 25.0  # seconds
