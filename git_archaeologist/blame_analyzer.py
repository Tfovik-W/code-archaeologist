"""
Git blame analyzer — track who wrote what and when.

Uses ``git blame`` to attribute every line of code to its author and commit.
"""

from __future__ import annotations

import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class BlameLine:
    """Attribution for a single line of code."""
    lineno: int
    commit_hash: str
    author: str
    date: datetime
    content: str
    filename: Optional[str] = None


@dataclass
class BlameSummary:
    """Summary of blame data for a file."""
    filepath: str
    total_lines: int = 0
    author_lines: dict[str, int] = field(default_factory=dict)
    author_percentages: dict[str, float] = field(default_factory=dict)
    oldest_line: Optional[datetime] = None
    newest_line: Optional[datetime] = None
    primary_author: Optional[str] = None
    lines_by_commit: dict[str, int] = field(default_factory=dict)


class BlameAnalyzer:
    """Analyze git blame data for files.

    Args:
        repo_path: Path to the git repository root.
    """

    def __init__(self, repo_path: str) -> None:
        self.repo_path = Path(repo_path).resolve()
        if not (self.repo_path / ".git").exists():
            raise ValueError(f"Not a git repository: {self.repo_path}")

    def _run_git(self, args: list[str]) -> str:
        result = subprocess.run(
            ["git"] + args,
            cwd=str(self.repo_path),
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.strip()

    def blame_file(self, filepath: str) -> list[BlameLine]:
        """Run git blame on a single file.

        Args:
            filepath: Path relative to the repo root.

        Returns:
            List of :class:`BlameLine`, one per line.
        """
        output = self._run_git([
            "blame", "--porcelain", filepath,
        ])

        if not output:
            return []

        lines: list[BlameLine] = []
        commits: dict[str, dict] = {}
        current_commit: Optional[str] = None
        lineno = 0

        for raw_line in output.split("\n"):
            # Header line: <hash> <orig_line> <final_line> [<num_lines>]
            header = re.match(r"^([0-9a-f]{40})\s+(\d+)\s+(\d+)", raw_line)
            if header:
                current_commit = header.group(1)
                lineno = int(header.group(3))
                if current_commit not in commits:
                    commits[current_commit] = {}
                continue

            if raw_line.startswith("author "):
                if current_commit:
                    commits[current_commit]["author"] = raw_line[7:]
                continue

            if raw_line.startswith("author-time "):
                if current_commit:
                    try:
                        ts = int(raw_line[12:])
                        commits[current_commit]["date"] = datetime.fromtimestamp(ts)
                    except (ValueError, OSError):
                        pass
                continue

            if raw_line.startswith("filename "):
                if current_commit:
                    commits[current_commit]["filename"] = raw_line[9:]
                continue

            if raw_line.startswith("\t"):
                content = raw_line[1:]
                info = commits.get(current_commit, {})
                lines.append(BlameLine(
                    lineno=lineno,
                    commit_hash=current_commit or "0" * 40,
                    author=info.get("author", "Unknown"),
                    date=info.get("date", datetime.min),
                    content=content,
                    filename=info.get("filename"),
                ))

        return lines

    def blame_summary(self, filepath: str) -> BlameSummary:
        """Get a summary of blame data for a file.

        Args:
            filepath: Path relative to the repo root.

        Returns:
            :class:`BlameSummary` with aggregated statistics.
        """
        lines = self.blame_file(filepath)
        if not lines:
            return BlameSummary(filepath=filepath)

        author_counts: Counter[str] = Counter()
        commit_counts: Counter[str] = Counter()
        dates: list[datetime] = []

        for line in lines:
            author_counts[line.author] += 1
            commit_counts[line.commit_hash] += 1
            if line.date != datetime.min:
                dates.append(line.date)

        total = len(lines)
        author_pct = {
            author: round(count / total * 100, 1)
            for author, count in author_counts.most_common()
        }

        primary = author_counts.most_common(1)[0][0] if author_counts else None

        return BlameSummary(
            filepath=filepath,
            total_lines=total,
            author_lines=dict(author_counts.most_common()),
            author_percentages=author_pct,
            oldest_line=min(dates) if dates else None,
            newest_line=max(dates) if dates else None,
            primary_author=primary,
            lines_by_commit=dict(commit_counts.most_common(20)),
        )

    def blame_directory(self, directory: str) -> dict[str, BlameSummary]:
        """Blame all Python files under a directory.

        Args:
            directory: Path relative to the repo root.

        Returns:
            Dict mapping filepath → :class:`BlameSummary`.
        """
        result = self._run_git(["ls-files", directory])
        if not result:
            return {}

        summaries: dict[str, BlameSummary] = {}
        for filepath in result.split("\n"):
            filepath = filepath.strip()
            if filepath.endswith(".py"):
                try:
                    summaries[filepath] = self.blame_summary(filepath)
                except Exception as exc:
                    print(f"Warning: blame failed for {filepath}: {exc}")

        return summaries

    def top_contributors(
        self,
        directory: Optional[str] = None,
        *,
        top_n: int = 10,
    ) -> list[tuple[str, int]]:
        """Get top contributors by lines of code.

        Args:
            directory: Optional subdirectory to limit analysis.
            top_n: Number of top contributors to return.

        Returns:
            List of (author_name, line_count) tuples.
        """
        global_counts: Counter[str] = Counter()

        if directory:
            summaries = self.blame_directory(directory)
            for summary in summaries.values():
                for author, count in summary.author_lines.items():
                    global_counts[author] += count
        else:
            # Blame all tracked Python files
            result = self._run_git(["ls-files", "*.py"])
            for filepath in result.split("\n"):
                filepath = filepath.strip()
                if filepath:
                    try:
                        s = self.blame_summary(filepath)
                        for author, count in s.author_lines.items():
                            global_counts[author] += count
                    except Exception:
                        pass

        return global_counts.most_common(top_n)
