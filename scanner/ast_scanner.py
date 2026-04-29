"""
AST-based Python code scanner.

Parses Python source files using the ``ast`` module and extracts structured
information about modules, classes, functions, imports, and potential design
patterns.
"""

from __future__ import annotations

import ast
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

class DesignPattern(str, Enum):
    """Detected design patterns."""
    SINGLETON = "singleton"
    FACTORY = "factory"
    STRATEGY = "strategy"
    OBSERVER = "observer"
    BUILDER = "builder"
    DECORATOR_PATTERN = "decorator_pattern"
    ADAPTER = "adapter"


@dataclass
class FunctionInfo:
    """Metadata for a single function or method."""
    name: str
    lineno: int
    end_lineno: Optional[int]
    args: list[str]
    defaults: list[str]
    decorators: list[str]
    docstring: Optional[str]
    is_method: bool = False
    is_static: bool = False
    is_classmethod: bool = False
    is_property: bool = False
    return_annotation: Optional[str] = None
    line_count: int = 0

    @property
    def signature(self) -> str:
        """Return a human-readable signature."""
        parts: list[str] = []
        for i, arg in enumerate(self.args):
            default_idx = i - (len(self.args) - len(self.defaults))
            if default_idx >= 0:
                parts.append(f"{arg}={self.defaults[default_idx]}")
            else:
                parts.append(arg)
        sig = ", ".join(parts)
        ret = f" -> {self.return_annotation}" if self.return_annotation else ""
        return f"{self.name}({sig}){ret}"


@dataclass
class ImportInfo:
    """A single import statement."""
    module: Optional[str]  # from X import Y → "X"; import X → "X"
    names: list[str]       # imported names
    is_from: bool          # True for ``from X import Y``
    lineno: int
    level: int = 0         # relative import level


@dataclass
class ClassInfo:
    """Metadata for a class."""
    name: str
    lineno: int
    end_lineno: Optional[int]
    bases: list[str]
    decorators: list[str]
    docstring: Optional[str]
    methods: list[FunctionInfo] = field(default_factory=list)
    class_variables: dict[str, str] = field(default_factory=dict)
    instance_variables: dict[str, str] = field(default_factory=dict)
    line_count: int = 0
    detected_patterns: list[DesignPattern] = field(default_factory=list)


@dataclass
class ModuleInfo:
    """Complete metadata for a single Python file."""
    filepath: str
    module_name: str
    docstring: Optional[str]
    classes: list[ClassInfo] = field(default_factory=list)
    functions: list[FunctionInfo] = field(default_factory=list)
    imports: list[ImportInfo] = field(default_factory=list)
    global_variables: dict[str, str] = field(default_factory=dict)
    line_count: int = 0
    detected_patterns: list[DesignPattern] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Visitor
# ---------------------------------------------------------------------------

class _ScannerVisitor(ast.NodeVisitor):
    """AST visitor that populates ModuleInfo."""

    def __init__(self, source: str) -> None:
        self.source = source
        self.source_lines = source.splitlines()
        self.module_info: Optional[ModuleInfo] = None
        self._current_class: Optional[ClassInfo] = None

    # helpers ---------------------------------------------------------------

    def _docstring(self, node: ast.AST) -> Optional[str]:
        """Extract docstring from a function/class/module."""
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, (ast.Constant, ast.Str)):
                val = body[0].value
                if isinstance(val, ast.Constant) and isinstance(val.value, str):
                    return val.value
                if isinstance(val, ast.Str):  # type: ignore[attr-defined]
                    return val.s
        return None

    def _decorators(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> list[str]:
        names: list[str] = []
        for dec in node.decorator_list:
            names.append(self._expr_to_str(dec))
        return names

    def _expr_to_str(self, node: ast.expr) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return f"{self._expr_to_str(node.value)}.{node.attr}"
        if isinstance(node, ast.Call):
            func = self._expr_to_str(node.func)
            return f"{func}(...)"
        if isinstance(node, ast.Constant):
            return repr(node.value)
        return "..."

    def _line_count(self, node: ast.AST) -> int:
        start = getattr(node, "lineno", 0)
        end = getattr(node, "end_lineno", start)
        return max(1, end - start + 1)

    # module ----------------------------------------------------------------

    def scan(self, filepath: str, tree: ast.Module) -> ModuleInfo:
        mod_name = Path(filepath).stem
        mi = ModuleInfo(
            filepath=filepath,
            module_name=mod_name,
            docstring=self._docstring(tree),
            line_count=self._line_count(tree),
        )
        self.module_info = mi
        self.generic_visit(tree)
        mi.detected_patterns = self._detect_module_patterns(mi)
        return mi

    # visitors --------------------------------------------------------------

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node, is_async=False)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node, is_async=True)

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef, *, is_async: bool) -> None:
        args = node.args
        all_args: list[str] = []
        defaults_str: list[str] = [self._expr_to_str(d) for d in args.defaults]

        for a in args.args:
            all_args.append(a.arg)
        if args.vararg:
            all_args.append(f"*{args.vararg.arg}")
        if args.kwarg:
            all_args.append(f"**{args.kwarg.arg}")
        for a in args.kwonlyargs:
            all_args.append(a.arg)

        decorators = self._decorators(node)
        is_static = "staticmethod" in decorators
        is_class = "classmethod" in decorators
        is_prop = "property" in decorators

        ret_ann: Optional[str] = None
        if node.returns:
            ret_ann = self._expr_to_str(node.returns)

        func = FunctionInfo(
            name=node.name,
            lineno=node.lineno,
            end_lineno=getattr(node, "end_lineno", None),
            args=all_args,
            defaults=defaults_str,
            decorators=decorators,
            docstring=self._docstring(node),
            is_method=self._current_class is not None,
            is_static=is_static,
            is_classmethod=is_class,
            is_property=is_prop,
            return_annotation=ret_ann,
            line_count=self._line_count(node),
        )

        if self._current_class is not None:
            self._current_class.methods.append(func)
        else:
            assert self.module_info is not None
            self.module_info.functions.append(func)

        # Don't recurse into nested defs for now
        self._detect_function_patterns(func, node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        bases = [self._expr_to_str(b) for b in node.bases]
        ci = ClassInfo(
            name=node.name,
            lineno=node.lineno,
            end_lineno=getattr(node, "end_lineno", None),
            bases=bases,
            decorators=self._decorators(node),
            docstring=self._docstring(node),
            line_count=self._line_count(node),
        )
        assert self.module_info is not None

        prev = self._current_class
        self._current_class = ci
        self.generic_visit(node)
        self._current_class = prev

        ci.detected_patterns = self._detect_class_patterns(ci)
        self.module_info.classes.append(ci)

    def visit_Import(self, node: ast.Import) -> None:
        assert self.module_info is not None
        for alias in node.names:
            self.module_info.imports.append(ImportInfo(
                module=alias.name,
                names=[alias.asname or alias.name],
                is_from=False,
                lineno=node.lineno,
            ))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        assert self.module_info is not None
        names = [a.name if a.asname is None else a.asname for a in node.names]
        self.module_info.imports.append(ImportInfo(
            module=node.module,
            names=names,
            is_from=True,
            lineno=node.lineno,
            level=node.level or 0,
        ))

    def visit_Assign(self, node: ast.Assign) -> None:
        """Capture top-level assignments as global variables."""
        if self._current_class is not None:
            # class-level assignment
            for target in node.targets:
                name = self._expr_to_str(target)
                val = self._expr_to_str(node.value)
                self._current_class.class_variables[name] = val
            return
        assert self.module_info is not None
        for target in node.targets:
            name = self._expr_to_str(target)
            self.module_info.global_variables[name] = self._expr_to_str(node.value)

    # pattern detection ------------------------------------------------------

    def _detect_module_patterns(self, mi: ModuleInfo) -> list[DesignPattern]:
        patterns: list[DesignPattern] = []
        # Strategy: module has an ABC / Protocol and multiple concrete implementations
        has_abc = any(b in ("ABC", "Protocol") for c in mi.classes for b in c.bases)
        concrete = sum(1 for c in mi.classes if c.bases and not any(b in ("ABC", "Protocol") for b in c.bases))
        if has_abc and concrete >= 2:
            patterns.append(DesignPattern.STRATEGY)
        return patterns

    def _detect_class_patterns(self, ci: ClassInfo) -> list[DesignPattern]:
        patterns: list[DesignPattern] = []
        method_names = {m.name for m in ci.methods}

        # Singleton
        if "__new__" in method_names or "__init_subclass__" in method_names:
            for m in ci.methods:
                if m.name == "__new__" and "cls" in m.args:
                    patterns.append(DesignPattern.SINGLETON)
                    break
        # Also detect via class-level _instance pattern
        if "_instance" in ci.class_variables:
            patterns.append(DesignPattern.SINGLETON)

        # Factory: has a classmethod that returns instances
        for m in ci.methods:
            if m.is_classmethod and m.name.startswith(("create", "make", "build", "from_")):
                patterns.append(DesignPattern.FACTORY)
                break

        # Observer: has subscribe/register/notify/on_event methods
        observer_methods = {"subscribe", "unsubscribe", "register", "unregister", "notify", "on_event", "add_listener", "remove_listener", "emit"}
        if observer_methods & method_names:
            patterns.append(DesignPattern.OBSERVER)

        # Builder: has build() and chainable setter methods
        if "build" in method_names:
            patterns.append(DesignPattern.BUILDER)

        # Adapter: wraps another object, delegates most calls
        if ci.bases and any("__getattr__" in method_names for _ in [1]):
            patterns.append(DesignPattern.ADAPTER)

        return patterns

    def _detect_function_patterns(self, fi: FunctionInfo, node: ast.AST) -> None:
        """Detect decorator-patterns at the function level."""
        if "wraps" in " ".join(fi.decorators) or any("wrapper" in d.lower() for d in fi.decorators):
            if self.module_info:
                if DesignPattern.DECORATOR_PATTERN not in self.module_info.detected_patterns:
                    self.module_info.detected_patterns.append(DesignPattern.DECORATOR_PATTERN)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def scan_file(filepath: str) -> ModuleInfo:
    """Parse a single Python file and return structured metadata.

    Args:
        filepath: Absolute or relative path to a ``.py`` file.

    Returns:
        :class:`ModuleInfo` describing the file contents.

    Raises:
        FileNotFoundError: If *filepath* does not exist.
        SyntaxError: If the file contains invalid Python syntax.
    """
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {filepath}")
    source = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(source, filename=str(path))
    visitor = _ScannerVisitor(source)
    return visitor.scan(str(path), tree)


def scan_directory(
    directory: str,
    *,
    exclude_dirs: set[str] | None = None,
    language: str = "python",
) -> list[ModuleInfo]:
    """Recursively scan all Python files under *directory*.

    Args:
        directory: Root directory to scan.
        exclude_dirs: Directory names to skip (e.g. ``{".git", "__pycache__", "venv"}``).
        language: Only ``"python"`` is supported currently.

    Returns:
        List of :class:`ModuleInfo`, one per scanned file.

    Raises:
        FileNotFoundError: If *directory* does not exist.
    """
    if not os.path.isdir(directory):
        raise FileNotFoundError(f"Directory not found: {directory}")

    if exclude_dirs is None:
        exclude_dirs = {".git", "__pycache__", "node_modules", ".tox", ".mypy_cache", "venv", ".venv", "env", ".eggs", "*.egg-info"}

    results: list[ModuleInfo] = []
    for root, dirs, files in os.walk(directory):
        dirs[:] = [d for d in dirs if d not in exclude_dirs and not d.endswith(".egg-info")]
        for fname in sorted(files):
            if fname.endswith(".py"):
                fpath = os.path.join(root, fname)
                try:
                    results.append(scan_file(fpath))
                except SyntaxError as exc:
                    print(f"Warning: skipping {fpath} (syntax error: {exc})")
                except Exception as exc:
                    print(f"Warning: skipping {fpath} ({exc})")
    return results
