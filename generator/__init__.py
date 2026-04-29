"""
Documentation Generator — produce architecture docs from analysis data.

Combines code structure and git history to generate reasoned analysis
and Markdown documentation.
"""

from __future__ import annotations

from .reasoner import CodebaseReasoner
from .doc_writer import DocWriter

__all__ = ["CodebaseReasoner", "DocWriter"]
