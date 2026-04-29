"""
Code Structure Scanner — parse Python codebases using AST.

Extracts module boundaries, classes, functions, imports, and design patterns.
"""

from __future__ import annotations

from .ast_scanner import scan_file, scan_directory, ModuleInfo, ClassInfo, FunctionInfo
from .dependency import DependencyGraph

__all__ = [
    "scan_file",
    "scan_directory",
    "ModuleInfo",
    "ClassInfo",
    "FunctionInfo",
    "DependencyGraph",
]
