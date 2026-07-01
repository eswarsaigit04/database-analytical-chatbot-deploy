"""
api/routes/dashboard/
======================
AI-generated dashboard routes — split from a monolithic file into:

  context.py        shared mutable state (vector_store, connections, locks)
  sql_helpers.py    SQL sanitisation, validation, repair, fingerprinting
  chart_helpers.py  Plotly rendering with Layer 1 column auto-heal
  schema_helpers.py schema + sample-data fetching from vector store / DB
  executor.py       _execute_component + _run_pipeline
  local_dataset.py  local CSV/XLSX support + pandas execution
  routes.py         Flask route handlers

app.py usage (unchanged):
    from api.routes.dashboard import dashboard_blueprint, init_dashboard_routes
"""

import threading
from typing import Dict

from flask import Blueprint

# Blueprint must be defined before routes.py imports it
dashboard_blueprint = Blueprint("dashboard", __name__)


def init_dashboard_routes(vector_store, cm_get_connection, cm_release_connection) -> None:
    """
    Wire shared singletons into the dashboard package.
    Called once from app.py at startup.
    """
    from . import context
    context._vector_store          = vector_store
    context._cm_get_connection     = cm_get_connection
    context._cm_release_connection = cm_release_connection


# Register routes on the blueprint.
# This import MUST come after dashboard_blueprint is defined.
from . import routes         # noqa: F401,E402
from . import kpi_routes     # noqa: F401,E402
from . import review_routes  # noqa: F401,E402
from . import shortlist_charts  # noqa: F401,E402

__all__ = ["dashboard_blueprint", "init_dashboard_routes"]
