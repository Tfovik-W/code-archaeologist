"""
Codebase reasoner — analyze code structure + git history to produce insights.

Takes the raw data from the scanner and git archaeologist modules and
produces structured analysis about module intent, architecture evolution,
and complexity hotspots.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Optional

from scanner.ast_scanner import ModuleInfo, ClassInfo, FunctionInfo, DesignPattern
from scanner.dependency import DependencyGraph, CouplingMetrics
from git_archaeologist.history import GitHistory, CommitInfo, FileChurn, RefactoringChain
from git_archaeologist.pr_linker import PRLinker, DecisionChain
from git_archaeologist.blame_analyzer import BlameAnalyzer, BlameSummary


@dataclass
class ModuleAnalysis:
    """Analysis result for a single module."""
    module_name: str
    filepath: str
    purpose: str = ""  # inferred purpose
    complexity_score: float = 0.0
    risk_level: str = "low"  # low | medium | high
    key_classes: list[str] = field(default_factory=list)
    key_functions: list[str] = field(default_factory=list)
    design_patterns: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    dependents: list[str] = field(default_factory=list)
    churn_score: float = 0.0
    primary_author: Optional[str] = None
    commit_count: int = 0
    evolution_notes: list[str] = field(default_factory=list)


@dataclass
class ArchitectureEvolution:
    """Timeline of architectural changes."""
    milestones: list[dict] = field(default_factory=list)
    refactoring_events: list[RefactoringChain] = field(default_factory=list)
    decision_points: list[DecisionChain] = field(default_factory=list)


@dataclass
class CodebaseAnalysis:
    """Complete analysis of a codebase."""
    repo_path: str
    modules: list[ModuleAnalysis] = field(default_factory=list)
    dependency_graph: Optional[DependencyGraph] = None
    coupling_metrics: dict[str, CouplingMetrics] = field(default_factory=dict)
    circular_dependencies: list[list[str]] = field(default_factory=list)
    evolution: ArchitectureEvolution = field(default_factory=ArchitectureEvolution)
    hotspots: list[FileChurn] = field(default_factory=list)
    repo_summary: dict = field(default_factory=dict)
    overall_risk: str = "low"
    total_files: int = 0
    total_classes: int = 0
    total_functions: int = 0


class CodebaseReasoner:
    """Analyze a codebase by combining structure and history data.

    Args:
        repo_path: Path to the git repository.
        depth: ``"quick"`` skips expensive git operations; ``"full"`` does everything.
    """

    def __init__(self, repo_path: str, *, depth: str = "full") -> None:
        self.repo_path = repo_path
        self.depth = depth

    def analyze(
        self,
        modules: list[ModuleInfo],
        dep_graph: DependencyGraph,
        git_history: Optional[GitHistory] = None,
    ) -> CodebaseAnalysis:
        """Run the full analysis pipeline.

        Args:
            modules: Scanned module data from the AST scanner.
            dep_graph: Dependency graph from the scanner.
            git_history: Optional git history data.

        Returns:
            :class:`CodebaseAnalysis` with all findings.
        """
        analysis = CodebaseAnalysis(
            repo_path=self.repo_path,
            dependency_graph=dep_graph,
            total_files=len(modules),
            total_classes=sum(len(m.classes) for m in modules),
            total_functions=sum(len(m.functions) for m in modules),
        )

        # Coupling metrics
        analysis.coupling_metrics = dep_graph.metrics()
        try:
            analysis.circular_dependencies = dep_graph.find_cycles()
        except Exception:
            pass

        # Hotspots and evolution (only in full mode with git data)
        if git_history and self.depth == "full":
            try:
                analysis.hotspots = git_history.hotspots(top_n=20)
            except Exception:
                pass

            try:
                analysis.repo_summary = git_history.repo_summary()
            except Exception:
                pass

            # Refactoring chains
            try:
                chains = git_history.find_refactoring_chains()
                analysis.evolution.refactoring_events = chains
            except Exception:
                pass

            # Decision chains from PR linker
            try:
                linker = PRLinker(git_history)
                analysis.evolution.decision_points = linker.build_decision_chains()
            except Exception:
                pass

            # Build milestones from commit history
            try:
                commits = git_history.list_commits(max_count=500)
                analysis.evolution.milestones = self._build_milestones(commits)
            except Exception:
                pass

        # Per-module analysis
        hotspot_map = {h.filepath: h for h in analysis.hotspots}
        blame_analyzer: Optional[BlameAnalyzer] = None
        if git_history:
            try:
                blame_analyzer = BlameAnalyzer(self.repo_path)
            except Exception:
                pass

        for mod in modules:
            ma = self._analyze_module(mod, dep_graph, analysis, hotspot_map, blame_analyzer)
            analysis.modules.append(ma)

        # Overall risk
        high_risk = sum(1 for m in analysis.modules if m.risk_level == "high")
        if high_risk > len(analysis.modules) * 0.3:
            analysis.overall_risk = "high"
        elif high_risk > len(analysis.modules) * 0.1 or analysis.circular_dependencies:
            analysis.overall_risk = "medium"
        else:
            analysis.overall_risk = "low"

        return analysis

    def _analyze_module(
        self,
        mod: ModuleInfo,
        dep_graph: DependencyGraph,
        analysis: CodebaseAnalysis,
        hotspot_map: dict[str, FileChurn],
        blame_analyzer: Optional[BlameAnalyzer],
    ) -> ModuleAnalysis:
        """Produce analysis for a single module."""
        metrics = analysis.coupling_metrics.get(mod.module_name, CouplingMetrics())

        # Complexity score: line count + class count + function count + coupling
        complexity = (
            mod.line_count * 0.1
            + len(mod.classes) * 5
            + len(mod.functions) * 2
            + metrics.efferent * 3
            + metrics.afferent * 2
        )

        # Risk assessment
        risk = "low"
        if complexity > 100 or metrics.instability > 0.7:
            risk = "medium"
        if complexity > 200 or (metrics.instability > 0.8 and metrics.efferent > 5):
            risk = "high"
        # Circular dep boosts risk
        for cycle in analysis.circular_dependencies:
            if mod.module_name in cycle:
                risk = "high" if risk != "high" else "high"
                break

        # Infer purpose
        purpose = self._infer_purpose(mod)

        # Design patterns
        patterns = [p.value for p in mod.detected_patterns]
        for cls in mod.classes:
            patterns.extend(p.value for p in cls.detected_patterns)
        patterns = list(set(patterns))

        # Key classes and functions
        key_classes = [c.name for c in mod.classes]
        key_functions = [f.name for f in mod.functions if not f.name.startswith("_")]

        # Churn
        churn = hotspot_map.get(mod.filepath)
        churn_score = churn.churn_score if churn else 0.0

        # Primary author from blame
        primary_author: Optional[str] = None
        commit_count = 0
        if blame_analyzer:
            try:
                bs = blame_analyzer.blame_summary(mod.filepath)
                primary_author = bs.primary_author
                commit_count = len(bs.lines_by_commit)
            except Exception:
                pass

        # Dependencies
        deps = sorted(dep_graph.dependencies_of(mod.module_name))
        dependents = sorted(dep_graph.dependents_of(mod.module_name))

        return ModuleAnalysis(
            module_name=mod.module_name,
            filepath=mod.filepath,
            purpose=purpose,
            complexity_score=round(complexity, 1),
            risk_level=risk,
            key_classes=key_classes,
            key_functions=key_functions,
            design_patterns=patterns,
            dependencies=deps,
            dependents=dependents,
            churn_score=churn_score,
            primary_author=primary_author,
            commit_count=commit_count,
        )

    def _infer_purpose(self, mod: ModuleInfo) -> str:
        """Heuristically infer a module's purpose."""
        # Use docstring if available
        if mod.docstring:
            first_line = mod.docstring.strip().split("\n")[0]
            if len(first_line) > 10:
                return first_line

        # Infer from name and contents
        name = mod.module_name.lower()
        if "test" in name:
            return "Unit tests"
        if "util" in name or "helper" in name:
            return "Utility functions"
        if "config" in name or "setting" in name:
            return "Configuration management"
        if "model" in name:
            return "Data models"
        if "api" in name or "view" in name or "endpoint" in name:
            return "API/interface layer"
        if "db" in name or "database" in name or "repo" in name:
            return "Data access layer"
        if "service" in name:
            return "Business logic service"
        if "cli" in name:
            return "CLI interface"
        if "__init__" in name:
            return "Package initialization"
        if "main" in name:
            return "Application entry point"

        # Fall back to class/function description
        if mod.classes:
            return f"Defines {len(mod.classes)} class(es): {', '.join(c.name for c in mod.classes[:3])}"
        if mod.functions:
            return f"Provides {len(mod.functions)} function(s): {', '.join(f.name for f in mod.functions[:3])}"

        return "Module"

    def _build_milestones(self, commits: list[CommitInfo]) -> list[dict]:
        """Build architecture milestones from commit messages."""
        milestone_keywords = {
            "initial": "Project initialization",
            "first": "Project initialization",
            "v1": "Version 1.0 release",
            "v2": "Version 2.0 release",
            "release": "Release",
            "migrate": "Migration event",
            "rewrite": "Major rewrite",
            "architecture": "Architecture change",
            "redesign": "Major redesign",
            "breaking": "Breaking change",
        }
        milestones: list[dict] = []
        for commit in commits:
            msg = commit.subject.lower()
            for keyword, label in milestone_keywords.items():
                if keyword in msg:
                    milestones.append({
                        "date": commit.date.isoformat(),
                        "hash": commit.short_hash,
                        "subject": commit.subject,
                        "label": label,
                        "author": commit.author,
                    })
                    break

        # Keep it manageable — limit to 20 most recent
        return milestones[:20]
