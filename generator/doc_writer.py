"""
Documentation writer — generate Markdown docs from analysis results.

Produces architecture overviews with Mermaid diagrams, module-by-module
intent docs, evolution timelines, onboarding guides, and decision logs.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from .reasoner import CodebaseAnalysis, ModuleAnalysis


class DocWriter:
    """Generate documentation from analysis results.

    Args:
        analysis: A :class:`CodebaseAnalysis` from the reasoner.
        output_dir: Directory to write documentation files to.
        fmt: Output format — ``"md"`` or ``"json"``.
    """

    def __init__(
        self,
        analysis: CodebaseAnalysis,
        output_dir: str,
        *,
        fmt: str = "md",
    ) -> None:
        self.analysis = analysis
        self.output_dir = Path(output_dir)
        self.fmt = fmt

    def write(self) -> list[str]:
        """Generate all documentation files.

        Returns:
            List of file paths that were written.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)

        if self.fmt == "json":
            return self._write_json()
        return self._write_markdown()

    # ------------------------------------------------------------------
    # Markdown output
    # ------------------------------------------------------------------

    def _write_markdown(self) -> list[str]:
        files: list[str] = []
        files.append(self._write_overview())
        files.append(self._write_module_docs())
        files.append(self._write_dependency_graph())
        files.append(self._write_evolution_timeline())
        files.append(self._write_onboarding_guide())
        files.append(self._write_decision_log())
        files.append(self._write_hotspot_report())
        return [f for f in files if f]

    def _write_overview(self) -> str:
        """Generate the architecture overview document."""
        a = self.analysis
        lines = [
            "# Architecture Overview",
            "",
            f"**Repository:** `{a.repo_path}`  ",
            f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M')}  ",
            f"**Overall Risk:** {a.overall_risk.upper()}  ",
            "",
            "## Summary",
            "",
            f"| Metric | Value |",
            f"|--------|-------|",
            f"| Python Files | {a.total_files} |",
            f"| Classes | {a.total_classes} |",
            f"| Functions | {a.total_functions} |",
            f"| Circular Dependencies | {len(a.circular_dependencies)} |",
            f"| Risk Level | {a.overall_risk} |",
            "",
        ]

        if a.repo_summary:
            rs = a.repo_summary
            lines.extend([
                "## Repository History",
                "",
                f"- **Total Commits:** {rs.get('total_commits', 'N/A')}",
                f"- **Files Tracked:** {rs.get('file_count', 'N/A')}",
            ])
            date_range = rs.get("date_range", {})
            if date_range:
                lines.append(f"- **Date Range:** {date_range.get('earliest', '?')} → {date_range.get('latest', '?')}")
            lines.append("")

            top_authors = rs.get("top_authors", {})
            if top_authors:
                lines.extend([
                    "### Top Contributors",
                    "",
                    "| Author | Commits |",
                    "|--------|---------|",
                ])
                for author, count in list(top_authors.items())[:10]:
                    lines.append(f"| {author} | {count} |")
                lines.append("")

        # Module overview table
        lines.extend([
            "## Modules",
            "",
            "| Module | Purpose | Risk | Complexity | Churn |",
            "|--------|---------|------|-----------|-------|",
        ])
        for m in sorted(a.modules, key=lambda m: m.complexity_score, reverse=True):
            risk_icon = {"low": "🟢", "medium": "🟡", "high": "🔴"}.get(m.risk_level, "⚪")
            lines.append(
                f"| `{m.module_name}` | {m.purpose[:60]} | {risk_icon} {m.risk_level} "
                f"| {m.complexity_score} | {m.churn_score:.2f} |"
            )
        lines.append("")

        # Circular dependencies
        if a.circular_dependencies:
            lines.extend([
                "## ⚠️ Circular Dependencies",
                "",
            ])
            for i, cycle in enumerate(a.circular_dependencies, 1):
                lines.append(f"{i}. `{'` → `'.join(cycle)}`")
            lines.append("")

        path = self.output_dir / "architecture-overview.md"
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _write_module_docs(self) -> str:
        """Generate per-module documentation."""
        lines = [
            "# Module Documentation",
            "",
            "Detailed analysis of each module in the codebase.",
            "",
        ]

        for m in sorted(self.analysis.modules, key=lambda x: x.filepath):
            lines.extend(self._module_section(m))
            lines.append("---")
            lines.append("")

        path = self.output_dir / "modules.md"
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _module_section(self, m: ModuleAnalysis) -> list[str]:
        """Generate docs section for a single module."""
        risk_icon = {"low": "🟢", "medium": "🟡", "high": "🔴"}.get(m.risk_level, "⚪")
        lines = [
            f"## `{m.module_name}`",
            "",
            f"**File:** `{m.filepath}`  ",
            f"**Purpose:** {m.purpose}  ",
            f"**Risk:** {risk_icon} {m.risk_level}  ",
            f"**Complexity Score:** {m.complexity_score}  ",
            "",
        ]

        if m.design_patterns:
            lines.append(f"**Design Patterns:** {', '.join(m.design_patterns)}  ")

        if m.primary_author:
            lines.append(f"**Primary Author:** {m.primary_author} ({m.commit_count} commits)  ")

        lines.append("")

        if m.key_classes:
            lines.extend([
                "### Classes",
                "",
            ])
            for cls in m.key_classes:
                lines.append(f"- `{cls}`")
            lines.append("")

        if m.key_functions:
            lines.extend([
                "### Public Functions",
                "",
            ])
            for func in m.key_functions:
                lines.append(f"- `{func}()`")
            lines.append("")

        if m.dependencies:
            lines.extend([
                "### Dependencies",
                "",
                "This module imports from:",
            ])
            for dep in m.dependencies:
                lines.append(f"- `{dep}`")
            lines.append("")

        if m.dependents:
            lines.extend([
                "### Dependents",
                "",
                "This module is imported by:",
            ])
            for dep in m.dependents:
                lines.append(f"- `{dep}`")
            lines.append("")

        if m.evolution_notes:
            lines.extend([
                "### Evolution Notes",
                "",
            ])
            for note in m.evolution_notes:
                lines.append(f"- {note}")
            lines.append("")

        return lines

    def _write_dependency_graph(self) -> str:
        """Generate the dependency graph document with Mermaid diagram."""
        a = self.analysis
        lines = [
            "# Dependency Graph",
            "",
        ]

        if a.dependency_graph:
            mermaid = a.dependency_graph.to_mermaid()
            lines.extend([
                "## Module Dependencies",
                "",
                "```mermaid",
                mermaid,
                "```",
                "",
            ])

        # Coupling metrics table
        if a.coupling_metrics:
            lines.extend([
                "## Coupling Metrics",
                "",
                "| Module | Afferent (Ca) | Efferent (Ce) | Instability |",
                "|--------|--------------|--------------|-------------|",
            ])
            for name, m in sorted(a.coupling_metrics.items(), key=lambda x: x[1].instability, reverse=True):
                lines.append(f"| `{name}` | {m.afferent} | {m.efferent} | {m.instability:.3f} |")
            lines.append("")

            lines.extend([
                "### Interpreting Instability",
                "",
                "- **0.0** = Completely stable (many dependents, no dependencies)",
                "- **1.0** = Completely unstable (many dependencies, no dependents)",
                "- Ideal: modules with many dependents should be stable (low instability)",
                "",
            ])

        path = self.output_dir / "dependencies.md"
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _write_evolution_timeline(self) -> str:
        """Generate the evolution timeline document."""
        e = self.analysis.evolution
        lines = [
            "# Architecture Evolution Timeline",
            "",
        ]

        # Milestones
        if e.milestones:
            lines.extend([
                "## Milestones",
                "",
                "| Date | Commit | Event | Author |",
                "|------|--------|-------|--------|",
            ])
            for ms in e.milestones:
                lines.append(
                    f"| {ms['date'][:10]} | `{ms['hash']}` | {ms['subject'][:60]} | {ms['author']} |"
                )
            lines.append("")

        # Refactoring chains
        if e.refactoring_events:
            lines.extend([
                "## Refactoring Events",
                "",
                f"Detected **{len(e.refactoring_events)}** refactoring chains:",
                "",
            ])
            for chain in e.refactoring_events:
                lines.extend([
                    f"### {chain.description}",
                    "",
                    f"- **Commits:** {len(chain.commits)}",
                    f"- **Files involved:** {len(chain.files_involved)}",
                    "",
                ])
                for c in chain.commits[:5]:
                    lines.append(f"  - `{c.short_hash}` {c.subject} ({c.date.strftime('%Y-%m-%d')})")
                if len(chain.commits) > 5:
                    lines.append(f"  - ... and {len(chain.commits) - 5} more")
                lines.append("")

        if not e.milestones and not e.refactoring_events:
            lines.append("_No significant architectural evolution events detected._\n")

        path = self.output_dir / "evolution.md"
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _write_onboarding_guide(self) -> str:
        """Generate a new-developer onboarding guide."""
        a = self.analysis
        lines = [
            "# Onboarding Guide",
            "",
            "Welcome! This guide helps new developers understand the codebase.",
            "",
            "## Quick Facts",
            "",
            f"- **{a.total_files}** Python files",
            f"- **{a.total_classes}** classes",
            f"- **{a.total_functions}** functions",
            f"- **Risk level:** {a.overall_risk}",
            "",
        ]

        # Start here
        low_complexity = [m for m in a.modules if m.complexity_score < 20]
        high_complexity = [m for m in a.modules if m.complexity_score >= 50]

        lines.extend([
            "## Start Here",
            "",
            "Begin with these modules to understand the codebase:",
            "",
        ])

        # Entry points
        entry_points = [m for m in a.modules if "main" in m.module_name.lower() or "cli" in m.module_name.lower() or "app" in m.module_name.lower()]
        if entry_points:
            lines.append("### Entry Points")
            lines.append("")
            for m in entry_points:
                lines.append(f"- **`{m.module_name}`** — {m.purpose}")
            lines.append("")

        # Core modules (highest afferent coupling — most depended upon)
        core = sorted(a.modules, key=lambda m: a.coupling_metrics.get(m.module_name, a.coupling_metrics.get(m.module_name, type('', (), {'afferent': 0})())).afferent if hasattr(a.coupling_metrics.get(m.module_name, type('', (), {'afferent': 0})()), 'afferent') else 0, reverse=True)[:5]
        if core:
            lines.extend([
                "### Core Modules (most depended upon)",
                "",
            ])
            for m in core:
                ca = a.coupling_metrics.get(m.module_name)
                dep_count = ca.afferent if ca else 0
                lines.append(f"- **`{m.module_name}`** — {m.purpose} (depended on by {dep_count} modules)")
            lines.append("")

        # Caution areas
        if high_complexity:
            lines.extend([
                "## ⚠️ Caution — High Complexity Areas",
                "",
                "These modules have high complexity and may need extra care:",
                "",
            ])
            for m in sorted(high_complexity, key=lambda x: x.complexity_score, reverse=True)[:10]:
                lines.append(f"- **`{m.module_name}`** — complexity: {m.complexity_score}, risk: {m.risk_level}")
            lines.append("")

        if a.circular_dependencies:
            lines.extend([
                "## 🔄 Circular Dependencies",
                "",
                "These circular imports may cause issues:",
                "",
            ])
            for cycle in a.circular_dependencies:
                lines.append(f"- `{'` → `'.join(cycle)}`")
            lines.append("")

        # Architecture patterns
        all_patterns: set[str] = set()
        for m in a.modules:
            all_patterns.update(m.design_patterns)
        if all_patterns:
            lines.extend([
                "## Design Patterns Used",
                "",
            ])
            for p in sorted(all_patterns):
                lines.append(f"- **{p}**")
            lines.append("")

        path = self.output_dir / "onboarding.md"
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _write_decision_log(self) -> str:
        """Generate the architectural decision log."""
        e = self.analysis.evolution
        lines = [
            "# Decision Log",
            "",
            "Key architectural decisions found in the commit history.",
            "",
        ]

        if e.decision_points:
            for chain in e.decision_points:
                ref = chain.reference
                lines.extend([
                    f"## #{ref.number} ({ref.kind})",
                    "",
                    f"**Commits:** {len(chain.commits)}  ",
                    f"**Files:** {len(chain.files_involved)}  ",
                    "",
                    "### Related Commits",
                    "",
                ])
                for c in chain.commits[:10]:
                    lines.append(f"- `{c.short_hash}` {c.subject} ({c.date.strftime('%Y-%m-%d')} by {c.author})")
                if len(chain.commits) > 10:
                    lines.append(f"- ... and {len(chain.commits) - 10} more")
                lines.append("")

                if chain.files_involved:
                    lines.extend([
                        "### Files Involved",
                        "",
                    ])
                    for f in sorted(chain.files_involved)[:15]:
                        lines.append(f"- `{f}`")
                    if len(chain.files_involved) > 15:
                        lines.append(f"- ... and {len(chain.files_involved) - 15} more")
                    lines.append("")
                lines.append("---")
                lines.append("")
        else:
            lines.append("_No linked PR/issue decision chains detected._\n")

        path = self.output_dir / "decisions.md"
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _write_hotspot_report(self) -> str:
        """Generate the hotspot / churn report."""
        a = self.analysis
        lines = [
            "# Code Hotspots",
            "",
            "Files with the highest change frequency (potential problem areas).",
            "",
        ]

        if a.hotspots:
            lines.extend([
                "| # | File | Commits | Authors | Churn Score |",
                "|---|------|---------|---------|-------------|",
            ])
            for i, h in enumerate(a.hotspots, 1):
                lines.append(
                    f"| {i} | `{h.filepath}` | {h.commit_count} | {len(h.authors)} | {h.churn_score:.3f} |"
                )
            lines.append("")
        else:
            lines.append("_No hotspot data available (run with `--depth full`)._  \n")

        path = self.output_dir / "hotspots.md"
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    # ------------------------------------------------------------------
    # JSON output
    # ------------------------------------------------------------------

    def _write_json(self) -> list[str]:
        """Write a single JSON file with all analysis data."""
        a = self.analysis
        data = {
            "repo_path": a.repo_path,
            "generated_at": datetime.now().isoformat(),
            "overall_risk": a.overall_risk,
            "total_files": a.total_files,
            "total_classes": a.total_classes,
            "total_functions": a.total_functions,
            "circular_dependencies": a.circular_dependencies,
            "repo_summary": a.repo_summary,
            "modules": [
                {
                    "module_name": m.module_name,
                    "filepath": m.filepath,
                    "purpose": m.purpose,
                    "complexity_score": m.complexity_score,
                    "risk_level": m.risk_level,
                    "design_patterns": m.design_patterns,
                    "key_classes": m.key_classes,
                    "key_functions": m.key_functions,
                    "dependencies": m.dependencies,
                    "dependents": m.dependents,
                    "churn_score": m.churn_score,
                    "primary_author": m.primary_author,
                    "commit_count": m.commit_count,
                }
                for m in a.modules
            ],
            "coupling_metrics": {
                name: {"afferent": m.afferent, "efferent": m.efferent, "instability": m.instability}
                for name, m in a.coupling_metrics.items()
            },
            "hotspots": [
                {
                    "filepath": h.filepath,
                    "commit_count": h.commit_count,
                    "authors": len(h.authors),
                    "churn_score": h.churn_score,
                }
                for h in a.hotspots
            ],
            "evolution": {
                "milestones": a.evolution.milestones,
                "refactoring_chains": len(a.evolution.refactoring_events),
                "decision_chains": len(a.evolution.decision_points),
            },
        }

        path = self.output_dir / "analysis.json"
        path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        return [str(path)]
