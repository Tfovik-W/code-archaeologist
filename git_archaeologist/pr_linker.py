"""
PR/Issue linker — parse PR and issue references from commit messages.

Links related commits into decision chains based on shared PR/issue numbers.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from .history import CommitInfo, GitHistory


@dataclass
class PRReference:
    """A reference to a PR or issue found in a commit message."""
    number: int
    kind: str  # "pull_request" | "issue" | "unknown"
    raw_match: str
    context: str = ""  # surrounding text


@dataclass
class DecisionChain:
    """A group of commits linked by a shared PR or issue reference."""
    reference: PRReference
    commits: list[CommitInfo] = field(default_factory=list)
    files_involved: set[str] = field(default_factory=set)
    summary: str = ""


class PRLinker:
    """Parse PR/issue references from commit messages and link decision chains.

    Args:
        git_history: An initialized :class:`GitHistory` instance.
    """

    # Common patterns for PR/issue references in commit messages
    PATTERNS = [
        # GitHub/GitLab style: #123, (#123), fix #123, closes #123
        re.compile(
            r"(?:(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+)?#(\d+)",
            re.IGNORECASE,
        ),
        # Explicit PR references: PR-123, PR #123, pr/123
        re.compile(r"\bPR[\s\-#/](\d+)", re.IGNORECASE),
        # Jira-style: PROJ-123
        re.compile(r"\b([A-Z]{2,10})-(\d+)\b"),
        # GitHub full URL: github.com/org/repo/pull/123
        re.compile(r"github\.com/[^/]+/[^/]+/(?:pull|issues)/(\d+)"),
    ]

    # Keywords that indicate action on an issue
    ACTION_KEYWORDS = {
        "close": "pull_request",
        "closes": "pull_request",
        "closed": "pull_request",
        "fix": "pull_request",
        "fixes": "pull_request",
        "fixed": "pull_request",
        "resolve": "pull_request",
        "resolves": "pull_request",
        "resolved": "pull_request",
    }

    def __init__(self, git_history: GitHistory) -> None:
        self.git = git_history

    def extract_references(self, message: str) -> list[PRReference]:
        """Extract all PR/issue references from a commit message.

        Args:
            message: The full commit message (subject + body).

        Returns:
            List of :class:`PRReference` found.
        """
        refs: list[PRReference] = []
        seen: set[int] = set()

        for pattern in self.PATTERNS:
            for match in pattern.finditer(message):
                groups = match.groups()
                if len(groups) == 1:
                    raw_num = groups[0]
                elif len(groups) == 2:
                    raw_num = groups[1]
                else:
                    continue

                try:
                    num = int(raw_num)
                except ValueError:
                    continue

                if num in seen:
                    continue
                seen.add(num)

                # Determine kind
                kind = "unknown"
                context_start = max(0, match.start() - 30)
                context = message[context_start:match.end() + 10].strip()
                for keyword, k in self.ACTION_KEYWORDS.items():
                    if keyword in context.lower():
                        kind = k
                        break

                # Jira-style detection
                if len(groups) == 2:
                    kind = "issue"

                refs.append(PRReference(
                    number=num,
                    kind=kind,
                    raw_match=match.group(0),
                    context=context,
                ))

        return refs

    def build_decision_chains(
        self,
        *,
        max_commits: int = 500,
    ) -> list[DecisionChain]:
        """Group commits by shared PR/issue references.

        Args:
            max_commits: Number of commits to scan.

        Returns:
            List of :class:`DecisionChain` sorted by number of commits.
        """
        commits = self.git.list_commits(max_count=max_commits)

        # Map reference number → list of commits
        ref_map: dict[int, list[tuple[CommitInfo, PRReference]]] = defaultdict(list)

        for commit in commits:
            full_msg = commit.subject
            if commit.body:
                full_msg += "\n" + commit.body
            refs = self.extract_references(full_msg)
            for ref in refs:
                ref_map[ref.number].append((commit, ref))

        # Build chains
        chains: list[DecisionChain] = []
        for ref_num, commit_ref_pairs in ref_map.items():
            if len(commit_ref_pairs) < 2:
                continue  # Only interesting if linked by multiple commits
            first_ref = commit_ref_pairs[0][1]
            chain = DecisionChain(reference=first_ref)
            seen_hashes: set[str] = set()
            for commit, ref in commit_ref_pairs:
                if commit.hash not in seen_hashes:
                    chain.commits.append(commit)
                    seen_hashes.add(commit.hash)
                    chain.files_involved.update(commit.files_changed)
            chain.summary = (
                f"#{ref_num} ({first_ref.kind}) — "
                f"{len(chain.commits)} commits, "
                f"{len(chain.files_involved)} files"
            )
            chains.append(chain)

        chains.sort(key=lambda c: len(c.commits), reverse=True)
        return chains

    def get_references_for_file(
        self,
        filepath: str,
        *,
        max_commits: int = 200,
    ) -> list[PRReference]:
        """Get all PR/issue references mentioned in a file's commit history.

        Args:
            filepath: Path to the file.

        Returns:
            List of :class:`PRReference` found in that file's history.
        """
        commits = self.git.file_history(filepath, max_count=max_commits)
        all_refs: list[PRReference] = []
        seen: set[int] = set()
        for commit in commits:
            full_msg = f"{commit.subject}\n{commit.body}"
            for ref in self.extract_references(full_msg):
                if ref.number not in seen:
                    all_refs.append(ref)
                    seen.add(ref.number)
        return all_refs
