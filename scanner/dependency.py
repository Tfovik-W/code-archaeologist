"""
Module dependency graph builder.

Constructs an import-based dependency graph from scanned module data,
detects circular dependencies, and computes coupling metrics.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Optional

from .ast_scanner import ModuleInfo, ImportInfo


@dataclass
class CouplingMetrics:
    """Coupling metrics for a single module."""
    afferent: int = 0   # modules that depend on this one (incoming)
    efferent: int = 0   # modules this one depends on  (outgoing)
    instability: float = 0.0  # Ce / (Ca + Ce); 0 = stable, 1 = unstable
    abstractness: float = 0.0  # placeholder for future use


@dataclass
class DependencyEdge:
    """An edge in the dependency graph."""
    source: str      # module importing
    target: str      # imported module
    import_names: list[str] = field(default_factory=list)
    lineno: int = 0


class DependencyGraph:
    """Import-based dependency graph for a collection of modules.

    Args:
        modules: List of :class:`ModuleInfo` from the AST scanner.
    """

    def __init__(self, modules: list[ModuleInfo]) -> None:
        self.modules = {m.module_name: m for m in modules}
        self.filepath_map = {m.filepath: m.module_name for m in modules}
        self.edges: list[DependencyEdge] = []
        self.adjacency: dict[str, set[str]] = defaultdict(set)
        self.reverse_adjacency: dict[str, set[str]] = defaultdict(set)
        self._build(modules)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _build(self, modules: list[ModuleInfo]) -> None:
        # Build a lookup from top-level package name to module names
        known_modules = set(self.modules.keys())

        for mod in modules:
            for imp in mod.imports:
                target = self._resolve_import(imp, mod, known_modules)
                if target and target != mod.module_name:
                    edge = DependencyEdge(
                        source=mod.module_name,
                        target=target,
                        import_names=imp.names,
                        lineno=imp.lineno,
                    )
                    self.edges.append(edge)
                    self.adjacency[mod.module_name].add(target)
                    self.reverse_adjacency[target].add(mod.module_name)

    def _resolve_import(
        self,
        imp: ImportInfo,
        current: ModuleInfo,
        known: set[str],
    ) -> Optional[str]:
        """Resolve an import to a known module name, if possible."""
        if imp.module is None:
            return None

        # Relative import
        if imp.level and imp.level > 0:
            # Best-effort: strip levels and try matching
            parts = current.filepath.replace("\\", "/").split("/")
            base = "/".join(parts[: -imp.level]) if imp.level < len(parts) else ""
            candidate = imp.module.split(".")[-1] if imp.module else ""
            if candidate in known:
                return candidate
            return imp.module

        # Absolute import — try top-level package
        top = imp.module.split(".")[0]
        if top in known:
            return top
        if imp.module in known:
            return imp.module

        return None  # external or stdlib

    # ------------------------------------------------------------------
    # Circular dependency detection
    # ------------------------------------------------------------------

    def find_cycles(self) -> list[list[str]]:
        """Detect all simple cycles in the dependency graph using DFS.

        Returns:
            List of cycles, each represented as a list of module names.
        """
        cycles: list[list[str]] = []
        visited: set[str] = set()
        stack: set[str] = set()
        path: list[str] = []

        def dfs(node: str) -> None:
            if node in stack:
                # Found a cycle
                idx = path.index(node)
                cycle = path[idx:] + [node]
                # Normalize: rotate so smallest name is first
                min_idx = cycle[:-1].index(min(cycle[:-1]))
                normalized = cycle[min_idx:-1] + cycle[:min_idx] + [cycle[min_idx]]
                # Avoid duplicates (check if cycle already seen)
                for existing in cycles:
                    if existing[:-1] == normalized[:-1]:
                        return
                cycles.append(normalized)
                return
            if node in visited:
                return
            visited.add(node)
            stack.add(node)
            path.append(node)
            for neighbor in self.adjacency.get(node, set()):
                dfs(neighbor)
            path.pop()
            stack.remove(node)

        for node in self.modules:
            if node not in visited:
                dfs(node)

        return cycles

    # ------------------------------------------------------------------
    # Coupling metrics
    # ------------------------------------------------------------------

    def metrics(self) -> dict[str, CouplingMetrics]:
        """Calculate coupling metrics for every module.

        Returns:
            Dict mapping module name → :class:`CouplingMetrics`.
        """
        result: dict[str, CouplingMetrics] = {}
        for name in self.modules:
            ce = len(self.adjacency.get(name, set()))
            ca = len(self.reverse_adjacency.get(name, set()))
            total = ca + ce
            instability = ce / total if total > 0 else 0.0
            result[name] = CouplingMetrics(
                afferent=ca,
                efferent=ce,
                instability=round(instability, 3),
            )
        return result

    # ------------------------------------------------------------------
    # Topological sort
    # ------------------------------------------------------------------

    def topological_sort(self) -> list[str]:
        """Return modules in topological order (leaves first).

        Raises:
            ValueError: If the graph contains cycles.
        """
        in_degree: dict[str, int] = {n: 0 for n in self.modules}
        for edges_from in self.adjacency.values():
            for target in edges_from:
                in_degree[target] = in_degree.get(target, 0) + 1

        queue: deque[str] = deque(n for n, d in in_degree.items() if d == 0)
        order: list[str] = []

        while queue:
            node = queue.popleft()
            order.append(node)
            for neighbor in self.adjacency.get(node, set()):
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        if len(order) != len(self.modules):
            raise ValueError("Cannot topologically sort — graph contains cycles")

        return order

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------

    def dependents_of(self, module_name: str) -> set[str]:
        """Return modules that import *module_name*."""
        return self.reverse_adjacency.get(module_name, set())

    def dependencies_of(self, module_name: str) -> set[str]:
        """Return modules that *module_name* imports."""
        return self.adjacency.get(module_name, set())

    def to_mermaid(self) -> str:
        """Generate a Mermaid flowchart of the dependency graph."""
        lines = ["graph LR"]
        for edge in self.edges:
            src = edge.source.replace("-", "_")
            tgt = edge.target.replace("-", "_")
            label = ", ".join(edge.import_names[:3])
            if len(edge.import_names) > 3:
                label += ", ..."
            lines.append(f"    {src} -->|{label}| {tgt}")
        return "\n".join(lines)
