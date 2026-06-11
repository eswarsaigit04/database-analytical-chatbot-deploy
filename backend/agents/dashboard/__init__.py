"""
agents/dashboard package
Re-exports the public surface so callers can do:
    from agents.dashboard import DashboardAgent
"""

from agents.dashboard.agent import DashboardAgent

__all__ = ["DashboardAgent"]
