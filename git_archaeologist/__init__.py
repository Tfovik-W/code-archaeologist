"""
Git Archaeologist — mine git history for architectural insights.

This package uses ``subprocess`` to call ``git`` directly, avoiding
any third-party git library dependency.
"""

from __future__ import annotations

from .history import GitHistory, CommitInfo
from .pr_linker import PRLinker, PRReference
from .blame_analyzer import BlameAnalyzer, BlameLine

__all__ = [
    "GitHistory",
    "CommitInfo",
    "PRLinker",
    "PRReference",
    "BlameAnalyzer",
    "BlameLine",
]
