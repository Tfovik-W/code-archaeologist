#!/usr/bin/env python3
"""
Code Archaeologist — CLI entry point.

Mine git history and code structure to automatically generate
architecture documentation.

Usage:
    code-archaeologist analyze <repo>
    code-archaeologist scan <repo>
    code-archaeologist history <repo>
    code-archaeologist query <repo> "why was this refactored?"
    code-archaeologist report <repo>
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import click


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_repo(repo: str) -> str:
    """Resolve and validate repository path."""
    path = Path(repo).resolve()
    if not path.exists():
        click.secho(f"Error: path does not exist: {path}", fg="red", err=True)
        sys.exit(1)
    if not (path / ".git").exists():
        click.secho(f"Error: not a git repository: {path}", fg="red", err=True)
        sys.exit(1)
    return str(path)


def _output_dir(output_dir: str | None, repo: str) -> Path:
    """Compute output directory."""
    if output_dir:
        out = Path(output_dir)
    else:
        out = Path(repo) / ".archaeology"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _banner(text: str) -> None:
    """Print a styled banner."""
    click.echo()
    click.secho(f"{'─' * 60}", fg="cyan")
    click.secho(f"  {text}", fg="cyan", bold=True)
    click.secho(f"{'─' * 60}", fg="cyan")
    click.echo()


# ---------------------------------------------------------------------------
# CLI group
# ---------------------------------------------------------------------------

@click.group()
@click.version_option(version="1.0.0", prog_name="code-archaeologist")
def main() -> None:
    """
    Code Archaeologist — mine git history to generate architecture docs.

    Analyzes code structure and git history to answer the question:
    "Why was this code written this way?"
    """
    pass


# ---------------------------------------------------------------------------
# analyze — full pipeline
# ---------------------------------------------------------------------------

@main.command()
@click.argument("repo")
@click.option("--output-dir", "-o", default=None, help="Output directory (default: <repo>/.archaeology/)")
@click.option("--format", "fmt", type=click.Choice(["md", "json"]), default="md", help="Output format")
@click.option("--depth", type=click.Choice(["quick", "full"]), default="full", help="Analysis depth")
def analyze(repo: str, output_dir: str | None, fmt: str, depth: str) -> None:
    """Full analysis pipeline: scan + history + reason + generate docs."""
    repo = _resolve_repo(repo)
    out = _output_dir(output_dir, repo)
    _banner(f"Analyzing: {repo}")

    from scanner import scan_directory, DependencyGraph
    from git_archaeologist import GitHistory
    from generator import CodebaseReasoner, DocWriter

    # Step 1: Code structure
    click.secho("[1/4] Scanning code structure...", fg="yellow")
    t0 = time.time()
    modules = scan_directory(repo)
    click.echo(f"  Found {len(modules)} modules in {time.time()-t0:.1f}s")

    dep_graph = DependencyGraph(modules)

    # Step 2: Git history
    click.secho("[2/4] Mining git history...", fg="yellow")
    t0 = time.time()
    git_history = GitHistory(repo)
    summary = git_history.repo_summary()
    total_commits = summary.get("total_commits", 0)
    click.echo(f"  Found {total_commits} commits in {time.time()-t0:.1f}s")

    # Step 3: Reasoning
    click.secho("[3/4] Running analysis...", fg="yellow")
    t0 = time.time()
    reasoner = CodebaseReasoner(repo, depth=depth)
    analysis = reasoner.analyze(modules, dep_graph, git_history)
    click.echo(f"  Analyzed {len(analysis.modules)} modules in {time.time()-t0:.1f}s")

    # Step 4: Generate docs
    click.secho("[4/4] Generating documentation...", fg="yellow")
    writer = DocWriter(analysis, str(out), fmt=fmt)
    files_written = writer.write()

    click.echo()
    for f in files_written:
        click.secho(f"  ✓ {f}", fg="green")
    click.echo()
    click.secho(f"Done! {len(files_written)} files written to: {out}", fg="green", bold=True)
    click.echo()


# ---------------------------------------------------------------------------
# scan — code structure only
# ---------------------------------------------------------------------------

@main.command()
@click.argument("repo")
@click.option("--output-dir", "-o", default=None)
@click.option("--format", "fmt", type=click.Choice(["md", "json"]), default="md")
def scan(repo: str, output_dir: str | None, fmt: str) -> None:
    """Scan code structure only (no git history)."""
    repo = _resolve_repo(repo)
    out = _output_dir(output_dir, repo)
    _banner(f"Scanning: {repo}")

    from scanner import scan_directory, DependencyGraph
    from generator import CodebaseReasoner, DocWriter

    modules = scan_directory(repo)
    dep_graph = DependencyGraph(modules)

    click.echo(f"Modules: {len(modules)}")
    for m in modules:
        classes = len(m.classes)
        funcs = len(m.functions)
        click.echo(f"  {m.name}: {classes} classes, {funcs} functions")

    # Run analysis without git history
    reasoner = CodebaseReasoner(repo, depth="quick")
    analysis = reasoner.analyze(modules, dep_graph, git_history=None)

    writer = DocWriter(analysis, str(out), fmt=fmt)
    files_written = writer.write()

    click.echo()
    for f in files_written:
        click.secho(f"  ✓ {f}", fg="green")
    click.secho(f"\nDone! Written to: {out}", fg="green", bold=True)


# ---------------------------------------------------------------------------
# history — git history only
# ---------------------------------------------------------------------------

@main.command()
@click.argument("repo")
@click.option("--output-dir", "-o", default=None)
@click.option("--limit", "-n", default=20, help="Number of commits to show")
def history(repo: str, output_dir: str | None, limit: int) -> None:
    """Analyze git history only (no code scanning)."""
    repo = _resolve_repo(repo)
    _banner(f"Git History: {repo}")

    from git_archaeologist import GitHistory, PRLinker

    h = GitHistory(repo)
    summary = h.repo_summary()

    click.echo(f"Total commits: {summary.get('total_commits', 'N/A')}")
    click.echo(f"Files tracked: {summary.get('file_count', 'N/A')}")

    date_range = summary.get("date_range", {})
    if date_range:
        click.echo(f"Date range: {date_range.get('earliest', '?')} → {date_range.get('latest', '?')}")

    top_authors = summary.get("top_authors", {})
    if top_authors:
        click.secho("\nTop Contributors:", fg="yellow")
        for author, count in list(top_authors.items())[:10]:
            click.echo(f"  {author}: {count} commits")

    hotspots = h.hotspots(top_n=10)
    click.secho("\nTop Hotspots:", fg="yellow")
    for fc in hotspots:
        click.echo(f"  {fc.filepath}: {fc.commit_count} commits, churn={fc.churn_score:.1f}")

    # PR/Issue linking
    commits = h.list_commits(max_count=500)
    pr_linker = PRLinker(h)
    chains = pr_linker.build_decision_chains()
    click.echo(f"\nDecision chains: {len(chains)}")
    for dc in chains[:5]:
        click.echo(f"  [{dc.id}] {dc.description} ({len(dc.commits)} commits)")

    # Write output
    out = _output_dir(output_dir, repo)
    out_file = out / "history.md"
    lines = [f"# Git History Analysis\n", f"Repository: `{repo}`\n"]
    lines.append(f"Total commits: {summary.get('total_commits', 'N/A')}\n")
    lines.append("## Hotspots\n")
    for fc in hotspots:
        lines.append(f"- `{fc.filepath}` — {fc.commit_count} commits (churn: {fc.churn_score:.1f})")
    if chains:
        lines.append("\n## Decision Chains\n")
        for dc in chains:
            lines.append(f"- **[{dc.id}]** {dc.description} ({len(dc.commits)} commits)")
    out_file.write_text("\n".join(lines))

    click.secho(f"\n✓ Written to: {out_file}", fg="green")


# ---------------------------------------------------------------------------
# query — natural language
# ---------------------------------------------------------------------------

@main.command()
@click.argument("repo")
@click.argument("question")
@click.option("--format", "fmt", type=click.Choice(["text", "json"]), default="text")
def query(repo: str, question: str, fmt: str) -> None:
    """Ask a natural language question about the codebase."""
    repo = _resolve_repo(repo)

    from query_engine.engine import QueryEngine

    engine = QueryEngine(repo)
    result = engine.query(question)

    if fmt == "json":
        click.echo(json.dumps({
            "question": result.question,
            "answer": result.answer,
            "evidence": result.evidence,
            "confidence": result.confidence,
            "mode": result.mode,
        }, indent=2))
    else:
        click.secho(f"Q: {question}\n", fg="cyan", bold=True)
        click.secho(f"[mode: {result.mode} | confidence: {result.confidence:.0%}]", fg="yellow")
        click.echo()
        click.echo(result.answer)
        if result.evidence:
            click.echo()
            click.secho("Evidence:", fg="yellow")
            for ev in result.evidence[:5]:
                if ev.get("type") == "commit":
                    click.echo(f"  • commit {ev.get('hash', '')} — {ev.get('subject', '')}")
                elif ev.get("type") == "module":
                    click.echo(f"  • module {ev.get('name', '')} ({ev.get('filepath', '')})")


# ---------------------------------------------------------------------------
# report — generate full documentation (alias for analyze)
# ---------------------------------------------------------------------------

@main.command()
@click.argument("repo")
@click.option("--output-dir", "-o", default=None, help="Output directory")
def report(repo: str, output_dir: str | None) -> None:
    """Generate a full architecture documentation report."""
    repo = _resolve_repo(repo)
    ctx = click.get_current_context()
    ctx.invoke(analyze, repo=repo, output_dir=output_dir, fmt="md", depth="full")


if __name__ == "__main__":
    main()
