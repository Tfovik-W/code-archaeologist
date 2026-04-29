"""
Query Engine — natural language interface to code archaeology.

Ask questions about the codebase and get answers grounded in git history
and code structure analysis.
"""

from __future__ import annotations

from .engine import QueryEngine, QueryResult

__all__ = ["QueryEngine", "QueryResult"]
