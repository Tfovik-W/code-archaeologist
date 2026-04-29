"""
Git history mining using subprocess calls to ``git``.

Traces commit history for files and functions, calculates churn metrics,
and detects hotspots.
"""

from __future__ import annotations

import json
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class CommitInfo:
    """A single commit's metadata."""
    hash: str
    short_hash: str
    author: str
    email: str
    date: datetime
    subject: str
    body: str = ""
    files_changed: list[str] = field(default_factory=list)
    insertions: int = 0
    deletions: int = 0


@dataclass
class FileChurn:
    """Churn metrics for a single file."""
    filepath: str
    commit_count: int = 0
    total_insertions: int = 0
    total_deletions: int = 0
    authors: set[str] = field(default_factory=set)
    first_commit: Optional[datetime] = None
    last_commit: Optional[datetime] = None
    churn_score: float = 0.0  # normalized metric


@dataclass
class RefactoringChain:
    """A sequence of related commits that form a refactoring effort."""
    commits: list[CommitInfo]
    description: str = ""
    files_involved: set[str] = field(default_factory=set)


# ---------------------------------------------------------------------------
# Core class
# ---------------------------------------------------------------------------

class GitHistory:
    """Mine git history from a repository.

    Args:
        repo_path: Path to the git repository root.
    """

    def __init__(self, repo_path: str) -> None:
        self.repo_path = Path(repo_path).resolve()
        if not (self.repo_path / ".git").exists():
            raise ValueError(f"Not a git repository: {self.repo_path}")
        self._verify_git()

    def _verify_git(self) -> None:
        """Check that git is available."""
        try:
            subprocess.run(
                ["git", "--version"],
                cwd=str(self.repo_path),
                capture_output=True,
                check=True,
            )
        except FileNotFoundError:
            raise RuntimeError("git is not installed or not on PATH")

    def _run_git(self, args: list[str], *, check: bool = True) -> str:
        """Run a git command and return stdout."""
        result = subprocess.run(
            ["git"] + args,
            cwd=str(self.repo_path),
            capture_output=True,
            text=True,
            check=check,
        )
        return result.stdout.strip()

    # ------------------------------------------------------------------
    # Commit listing
    # ------------------------------------------------------------------

    def list_commits(
        self,
        *,
        filepath: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        author: Optional[str] = None,
        max_count: int = 500,
    ) -> list[CommitInfo]:
        """List commits, optionally filtered.

        Args:
            filepath: Limit to commits touching this file.
            since: ISO date string for start.
            until: ISO date string for end.
            author: Filter by author name/email.
            max_count: Maximum commits to return.

        Returns:
            List of :class:`CommitInfo` in reverse chronological order.
        """
        fmt = "%H%n%h%n%an%n%ae%n%aI%n%s%n%b<<<END>>>"
        cmd = ["log", f"--pretty=format:{fmt}", "--no-merges"]
        if max_count:
            cmd.append(f"-{max_count}")
        if since:
            cmd.append(f"--since={since}")
        if until:
            cmd.append(f"--until={until}")
        if author:
            cmd.append(f"--author={author}")
        if filepath:
            cmd.extend(["--", filepath])

        try:
            output = self._run_git(cmd, check=False)
        except subprocess.CalledProcessError:
            return []

        if not output:
            return []

        commits: list[CommitInfo] = []
        for chunk in output.split("<<<END>>>"):
            chunk = chunk.strip()
            if not chunk:
                continue
            lines = chunk.split("\n")
            if len(lines) < 6:
                continue

            h, short_h, author_name, email, date_str, subject = lines[:6]
            body = "\n".join(lines[6:]).strip()

            try:
                dt = datetime.fromisoformat(date_str)
            except ValueError:
                dt = datetime.now(timezone.utc)

            commits.append(CommitInfo(
                hash=h.strip(),
                short_hash=short_h.strip(),
                author=author_name.strip(),
                email=email.strip(),
                date=dt,
                subject=subject.strip(),
                body=body,
            ))

        return commits

    def get_commit_details(self, commit_hash: str) -> CommitInfo:
        """Get detailed info for a single commit including file stats."""
        fmt = "%H%n%h%n%an%n%ae%n%aI%n%s%n%b"
        output = self._run_git(["log", f"--pretty=format:{fmt}", "-1", commit_hash])
        lines = output.split("\n")
        h, short_h, author_name, email, date_str, subject = lines[:6]
        body = "\n".join(lines[6:]).strip()

        try:
            dt = datetime.fromisoformat(date_str)
        except ValueError:
            dt = datetime.now(timezone.utc)

        # Get files changed
        stat_output = self._run_git(
            ["diff-tree", "--no-commit-id", "-r", "--name-only", commit_hash],
            check=False,
        )
        files = [f for f in stat_output.split("\n") if f.strip()]

        # Get insertions/deletions
        numstat = self._run_git(
            ["diff-tree", "--no-commit-id", "--numstat", commit_hash],
            check=False,
        )
        ins, dels = 0, 0
        for line in numstat.split("\n"):
            parts = line.split("\t")
            if len(parts) >= 2:
                try:
                    ins += int(parts[0])
                    dels += int(parts[1])
                except ValueError:
                    pass

        return CommitInfo(
            hash=h.strip(),
            short_hash=short_h.strip(),
            author=author_name.strip(),
            email=email.strip(),
            date=dt,
            subject=subject.strip(),
            body=body,
            files_changed=files,
            insertions=ins,
            deletions=dels,
        )

    # ------------------------------------------------------------------
    # Churn & hotspot analysis
    # ------------------------------------------------------------------

    def file_churn(self, *, max_commits: int = 2000) -> dict[str, FileChurn]:
        """Calculate churn metrics for all files.

        Args:
            max_commits: Number of recent commits to analyze.

        Returns:
            Dict mapping filepath → :class:`FileChurn`.
        """
        commits = self.list_commits(max_count=max_commits)
        churn: dict[str, FileChurn] = {}

        for commit in commits:
            detailed = self.get_commit_details(commit.hash)
            for f in detailed.files_changed:
                if f not in churn:
                    churn[f] = FileChurn(filepath=f)
                fc = churn[f]
                fc.commit_count += 1
                fc.total_insertions += detailed.insertions // max(1, len(detailed.files_changed))
                fc.total_deletions += detailed.deletions // max(1, len(detailed.files_changed))
                fc.authors.add(commit.author)
                if fc.first_commit is None or commit.date < fc.first_commit:
                    fc.first_commit = commit.date
                if fc.last_commit is None or commit.date > fc.last_commit:
                    fc.last_commit = commit.date

        # Normalize churn scores
        max_churn = max((fc.commit_count for fc in churn.values()), default=1)
        for fc in churn.values():
            fc.churn_score = round(fc.commit_count / max_churn, 3) if max_churn > 0 else 0.0

        return churn

    def hotspots(self, *, top_n: int = 20, max_commits: int = 2000) -> list[FileChurn]:
        """Identify the most frequently changed files (hotspots).

        Args:
            top_n: Number of top hotspots to return.
            max_commits: Commits to analyze.

        Returns:
            Sorted list of :class:`FileChurn` (most changed first).
        """
        churn = self.file_churn(max_commits=max_commits)
        return sorted(churn.values(), key=lambda fc: fc.commit_count, reverse=True)[:top_n]

    # ------------------------------------------------------------------
    # Refactoring chains
    # ------------------------------------------------------------------

    def find_refactoring_chains(
        self,
        *,
        max_commits: int = 500,
        window_hours: int = 48,
        keywords: set[str] | None = None,
    ) -> list[RefactoringChain]:
        """Detect sequences of related refactoring commits.

        Groups commits by the same author within a time window that touch
        overlapping file sets and contain refactoring keywords.

        Args:
            max_commits: Commits to scan.
            window_hours: Max gap between commits to be considered part of a chain.
            keywords: Refactoring keywords to match. Defaults to common ones.

        Returns:
            List of detected :class:`RefactoringChain`.
        """
        if keywords is None:
            keywords = {
                "refactor", "rename", "extract", "move", "split",
                "merge", "reorganize", "restructure", "cleanup",
                "clean up", "simplify", "deduplicate", "decompose",
            }

        commits = self.list_commits(max_count=max_commits)

        def is_refactoring(c: CommitInfo) -> bool:
            msg = c.subject.lower()
            return any(kw in msg for kw in keywords)

        refactoring_commits = [c for c in commits if is_refactoring(c)]

        # Group by author and time proximity
        chains: list[RefactoringChain] = []
        # Sort by date
        refactoring_commits.sort(key=lambda c: c.date)

        used: set[int] = set()
        for i, commit in enumerate(refactoring_commits):
            if i in used:
                continue
            chain_commits = [commit]
            used.add(i)
            chain_files = set(commit.files_changed)

            for j in range(i + 1, len(refactoring_commits)):
                if j in used:
                    continue
                other = refactoring_commits[j]
                if other.author != commit.author:
                    continue
                time_gap = (other.date - chain_commits[-1].date).total_seconds() / 3600
                if time_gap > window_hours:
                    break
                # Check file overlap
                if chain_files & set(other.files_changed) or not chain_files:
                    chain_commits.append(other)
                    chain_files.update(other.files_changed)
                    used.add(j)

            if len(chain_commits) >= 2:
                chains.append(RefactoringChain(
                    commits=chain_commits,
                    description=f"Refactoring by {commit.author} ({len(chain_commits)} commits)",
                    files_involved=chain_files,
                ))

        return chains

    # ------------------------------------------------------------------
    # File history
    # ------------------------------------------------------------------

    def file_history(self, filepath: str, *, max_count: int = 100) -> list[CommitInfo]:
        """Get the full commit history for a specific file."""
        return self.list_commits(filepath=filepath, max_count=max_count)

    def function_history(
        self,
        filepath: str,
        function_name: str,
        *,
        max_count: int = 100,
    ) -> list[CommitInfo]:
        """Trace commits that touched a specific function.

        Uses ``git log -S`` (pickaxe) to find commits that changed
        the occurrence of the function name.
        """
        fmt = "%H%n%h%n%an%n%ae%n%aI%n%s%n%b<<<END>>>"
        cmd = [
            "log", f"--pretty=format:{fmt}", f"-S{function_name}",
            "--no-merges", f"-{max_count}", "--", filepath,
        ]
        try:
            output = self._run_git(cmd, check=False)
        except subprocess.CalledProcessError:
            return []

        if not output:
            return []

        commits: list[CommitInfo] = []
        for chunk in output.split("<<<END>>>"):
            chunk = chunk.strip()
            if not chunk:
                continue
            lines = chunk.split("\n")
            if len(lines) < 6:
                continue
            h, short_h, author_name, email, date_str, subject = lines[:6]
            body = "\n".join(lines[6:]).strip()
            try:
                dt = datetime.fromisoformat(date_str)
            except ValueError:
                dt = datetime.now(timezone.utc)
            commits.append(CommitInfo(
                hash=h.strip(),
                short_hash=short_h.strip(),
                author=author_name.strip(),
                email=email.strip(),
                date=dt,
                subject=subject.strip(),
                body=body,
            ))

        return commits

    # ------------------------------------------------------------------
    # Summary statistics
    # ------------------------------------------------------------------

    def repo_summary(self, *, max_commits: int = 2000) -> dict:
        """Generate a summary of the repository's history.

        Returns:
            Dict with keys: total_commits, top_authors, file_count,
            date_range, total_churn.
        """
        commits = self.list_commits(max_count=max_commits)
        if not commits:
            return {"total_commits": 0}

        author_counts: Counter[str] = Counter()
        for c in commits:
            author_counts[c.author] += 1

        churn = self.file_churn(max_commits=max_commits)

        return {
            "total_commits": len(commits),
            "top_authors": dict(author_counts.most_common(10)),
            "file_count": len(churn),
            "date_range": {
                "earliest": min(c.date for c in commits).isoformat(),
                "latest": max(c.date for c in commits).isoformat(),
            },
            "total_churn": {
                "total_insertions": sum(fc.total_insertions for fc in churn.values()),
                "total_deletions": sum(fc.total_deletions for fc in churn.values()),
            },
        }
