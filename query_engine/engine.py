"""
Natural language query engine for codebase analysis.

Supports two modes:
  1. LLM-powered (requires OPENAI_API_KEY) — full natural language understanding
  2. Keyword fallback — TF-IDF style keyword matching when no API key is set
"""

from __future__ import annotations

import os
import re
import json
from typing import Optional

from scanner.ast_scanner import ModuleInfo, scan_directory
from scanner.dependency import DependencyGraph
from git_archaeologist.history import GitHistory, CommitInfo
from git_archaeologist.pr_linker import PRLinker
from git_archaeologist.blame_analyzer import BlameAnalyzer


class QueryResult:
    """Result of a natural language query."""

    def __init__(
        self,
        question: str,
        answer: str,
        evidence: list[dict] | None = None,
        confidence: float = 0.0,
        mode: str = "keyword",
    ) -> None:
        self.question = question
        self.answer = answer
        self.evidence = evidence or []
        self.confidence = confidence
        self.mode = mode


class QueryEngine:
    """
    Natural language interface to the code archaeology system.

    Ask questions like:
        - "Why was the payment module refactored?"
        - "Who designed the auth system and what were the key decisions?"
        - "What is the most volatile part of the codebase?"
    """

    def __init__(self, repo_path: str) -> None:
        self.repo_path = repo_path
        self._history: Optional[GitHistory] = None
        self._modules: Optional[list[ModuleInfo]] = None

    # -- lazy loaders -------------------------------------------------------

    def _ensure_history(self) -> GitHistory:
        if self._history is None:
            self._history = GitHistory(self.repo_path)
        return self._history

    def _ensure_modules(self) -> list[ModuleInfo]:
        if self._modules is None:
            self._modules = scan_directory(self.repo_path)
        return self._modules

    # -- public API ---------------------------------------------------------

    def query(self, question: str) -> QueryResult:
        """
        Answer a natural language question about the codebase.

        Tries LLM first (if OPENAI_API_KEY is set), falls back to keyword search.
        """
        api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("LLM_API_KEY")
        if api_key:
            try:
                return self._llm_query(question, api_key)
            except Exception:
                pass  # fall through to keyword
        return self._keyword_query(question)

    # -- LLM mode -----------------------------------------------------------

    def _llm_query(self, question: str, api_key: str) -> QueryResult:
        """Use OpenAI-compatible API for full NL understanding."""
        import urllib.request

        context = self._gather_context(question)

        prompt = (
            "You are a code archaeologist. Based on the following context, "
            "answer the developer's question. Cite specific commit hashes, "
            "file paths, and dates when possible.\n\n"
            f"## Question\n{question}\n\n"
            f"## Context\n{context}\n\n"
            "## Answer\n"
        )

        base_url = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")
        model = os.environ.get("LLM_MODEL", "gpt-4o-mini")

        payload = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 1500,
        }).encode()

        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())

        answer = data["choices"][0]["message"]["content"]
        return QueryResult(
            question=question,
            answer=answer,
            evidence=self._extract_evidence(answer),
            confidence=0.85,
            mode="llm",
        )

    # -- keyword fallback mode -----------------------------------------------

    def _keyword_query(self, question: str) -> QueryResult:
        """Keyword-based search when no LLM is available."""
        keywords = self._extract_keywords(question)
        evidence: list[dict] = []

        # Search git history
        history = self._ensure_history()
        all_commits = history.list_commits(max_count=500)
        scored_commits: list[tuple[float, CommitInfo]] = []

        for commit in all_commits:
            score = self._score_text(f"{commit.subject} {commit.body}", keywords)
            if commit.files_changed:
                score += self._score_text(" ".join(commit.files_changed), keywords) * 1.5
            if score > 0:
                scored_commits.append((score, commit))

        scored_commits.sort(key=lambda x: x[0], reverse=True)

        # Search modules
        modules = self._ensure_modules()
        scored_modules: list[tuple[float, ModuleInfo]] = []
        for mod in modules:
            text = f"{mod.name} {mod.filepath}"
            if mod.docstring:
                text += f" {mod.docstring}"
            score = self._score_text(text, keywords)
            if score > 0:
                scored_modules.append((score, mod))

        scored_modules.sort(key=lambda x: x[0], reverse=True)

        # Build evidence
        for score, commit in scored_commits[:5]:
            evidence.append({
                "type": "commit",
                "hash": commit.short_hash,
                "author": commit.author,
                "date": commit.date.isoformat(),
                "subject": commit.subject,
                "files": commit.files_changed[:5],
                "relevance": round(score, 2),
            })

        for score, mod in scored_modules[:3]:
            evidence.append({
                "type": "module",
                "name": mod.name,
                "filepath": mod.filepath,
                "docstring": (mod.docstring or "")[:200],
                "relevance": round(score, 2),
            })

        # Compose answer
        answer = self._compose_answer(question, keywords, scored_commits, scored_modules)
        confidence = min(0.7, (scored_commits[0][0] if scored_commits else 0) * 0.1)

        return QueryResult(
            question=question,
            answer=answer,
            evidence=evidence,
            confidence=round(confidence, 2),
            mode="keyword",
        )

    # -- helpers -------------------------------------------------------------

    def _gather_context(self, question: str) -> str:
        """Gather relevant context for the LLM prompt."""
        keywords = self._extract_keywords(question)
        parts: list[str] = []

        # Recent relevant commits
        history = self._ensure_history()
        all_commits = history.list_commits(max_count=500)
        relevant = sorted(
            all_commits,
            key=lambda c: self._score_text(f"{c.subject} {c.body}", keywords),
            reverse=True,
        )[:10]
        if relevant:
            parts.append("### Relevant Commits")
            for c in relevant:
                parts.append(
                    f"- `{c.short_hash}` ({c.date:%Y-%m-%d}) {c.author}: {c.subject}"
                )
                if c.files_changed:
                    parts.append(f"  Files: {', '.join(c.files_changed[:5])}")

        # Relevant modules
        modules = self._ensure_modules()
        mod_scores = [
            (self._score_text(f"{m.name} {m.filepath} {m.docstring or ''}", keywords), m)
            for m in modules
        ]
        mod_scores.sort(key=lambda x: x[0], reverse=True)
        relevant_mods = [(s, m) for s, m in mod_scores[:5] if s > 0]
        if relevant_mods:
            parts.append("\n### Relevant Modules")
            for _, m in relevant_mods:
                parts.append(f"- `{m.name}` ({m.filepath})")
                if m.docstring:
                    parts.append(f"  {m.docstring[:150]}")

        # Hotspots
        try:
            hotspots = history.hotspots(top_n=3)
            if hotspots:
                parts.append("\n### High-Churn Files (hotspots)")
                for fc in hotspots:
                    parts.append(
                        f"- `{fc.filepath}` — {fc.commit_count} commits, "
                        f"churn score {fc.churn_score:.1f}"
                    )
        except Exception:
            pass

        return "\n".join(parts) if parts else "No relevant context found."

    def _extract_keywords(self, text: str) -> list[str]:
        """Extract meaningful keywords from a question."""
        stop_words = {
            "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
            "have", "has", "had", "do", "does", "did", "will", "would", "could",
            "should", "may", "might", "shall", "can", "need", "dare", "ought",
            "used", "to", "of", "in", "for", "on", "with", "at", "by", "from",
            "as", "into", "through", "during", "before", "after", "above", "below",
            "between", "out", "off", "over", "under", "again", "further", "then",
            "once", "here", "there", "when", "where", "why", "how", "all", "both",
            "each", "few", "more", "most", "other", "some", "such", "no", "nor",
            "not", "only", "own", "same", "so", "than", "too", "very", "just",
            "don", "now", "and", "but", "or", "if", "while", "about", "up",
            "it", "its", "this", "that", "these", "those", "what", "which",
            "who", "whom", "i", "me", "my", "we", "our", "you", "your",
            "he", "him", "his", "she", "her", "they", "them", "their",
        }
        words = re.findall(r"[a-zA-Z_]\w*", text.lower())
        return [w for w in words if w not in stop_words and len(w) > 2]

    def _score_text(self, text: str, keywords: list[str]) -> float:
        """Score text relevance against keywords."""
        text_lower = text.lower()
        score = 0.0
        for kw in keywords:
            if kw in text_lower:
                score += 1.0
                if re.search(rf"\b{re.escape(kw)}\b", text_lower):
                    score += 0.5
        return score

    def _compose_answer(
        self,
        question: str,
        keywords: list[str],
        commits: list[tuple[float, CommitInfo]],
        modules: list[tuple[float, ModuleInfo]],
    ) -> str:
        """Compose a human-readable answer from keyword search results."""
        parts: list[str] = []

        if not commits and not modules:
            return (
                f"I couldn't find relevant information about '{question}' "
                "in the codebase history. Try rephrasing or checking if the "
                "repository has enough commit history."
            )

        if commits:
            parts.append(
                f"Based on git history, I found {len(commits)} relevant commits:\n"
            )
            for score, c in commits[:5]:
                parts.append(
                    f"- **`{c.short_hash}`** ({c.date:%Y-%m-%d}) by {c.author}: "
                    f"{c.subject}"
                )
                if c.files_changed:
                    parts.append(f"  Files: {', '.join(c.files_changed[:5])}")

        if modules:
            parts.append(f"\nRelevant code modules:\n")
            for score, m in modules[:3]:
                parts.append(f"- **`{m.name}`** ({m.filepath})")
                if m.docstring:
                    parts.append(f"  {m.docstring[:200]}")

        return "\n".join(parts)

    def _extract_evidence(self, answer: str) -> list[dict]:
        """Extract commit hashes and file paths from an LLM answer."""
        evidence = []
        for m in re.finditer(r"\b([0-9a-f]{7,40})\b", answer):
            evidence.append({"type": "commit_hash", "value": m.group(1)})
        for m in re.finditer(r"`([^`]+\.(?:py|js|ts|go|rs|java|rb|cpp|c|h))`", answer):
            evidence.append({"type": "file", "value": m.group(1)})
        return evidence
