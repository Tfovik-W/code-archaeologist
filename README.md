# Code Archaeologist 🔍

> Mine git history and code structure to automatically generate architecture documentation.
> Answers the question: **"Why was this code written this way?"**

## Architecture

```mermaid
graph LR
    A[Code Structure<br/>Scanner] --> C[Reasoner]
    B[Git History<br/>Archaeologist] --> C
    C --> D[Doc Generator]
    E[Query Engine] --> A
    E --> B

    style A fill:#e1f5fe
    style B fill:#fff3e0
    style C fill:#e8f5e9
    style D fill:#fce4ec
    style E fill:#f3e5f5
```

### Modules

| Module | Purpose |
|--------|---------|
| `scanner/` | AST-based Python code analysis — classes, functions, imports, design patterns, dependency graphs |
| `git_archaeologist/` | Git history mining — commit tracing, churn metrics, hotspot detection, PR/issue linking, blame analysis |
| `generator/` | Reasoning engine + Markdown documentation writer with Mermaid diagrams |
| `query_engine/` | Natural language queries — LLM-powered or keyword fallback |
| `cli.py` | Click-based CLI with `analyze`, `scan`, `history`, `query`, `report` commands |

## Installation

```bash
# Clone or extract the project
cd code-archaeologist

# Install in development mode
pip install -e .

# Or just install dependencies
pip install click
```

### Optional: LLM support

```bash
pip install -e ".[llm]"
export OPENAI_API_KEY="sk-..."
# Or for any OpenAI-compatible API:
export LLM_BASE_URL="https://your-api.com/v1"
export LLM_MODEL="your-model-name"
```

## Usage

### Full Analysis

```bash
# Analyze a repository — generates full architecture docs
code-archaeologist analyze /path/to/repo

# Custom output directory
code-archaeologist analyze /path/to/repo -o ./docs

# JSON output
code-archaeologist analyze /path/to/repo --format json

# Quick mode (skips expensive git operations)
code-archaeologist analyze /path/to/repo --depth quick
```

### Code Structure Only

```bash
code-archaeologist scan /path/to/repo
```

### Git History Only

```bash
code-archaeologist history /path/to/repo --limit 50
```

### Natural Language Queries

```bash
# With LLM (set OPENAI_API_KEY)
code-archaeologist query /path/to/repo "Why was the payment module refactored?"

# Keyword fallback (no API key needed)
code-archaeologist query /path/to/repo "authentication design decisions"

# JSON output
code-archaeologist query /path/to/repo "database migration history" --format json
```

### Generate Report

```bash
code-archaeologist report /path/to/repo
```

## Output

The tool generates documentation in `<repo>/.archaeology/` (customizable with `-o`):

### Markdown mode (default)
- `architecture-overview.md` — Summary, module table, risk assessment, Mermaid dependency graph
- `module-documentation.md` — Per-module deep dive with intent, patterns, and evolution notes
- `dependency-graph.md` — Visual dependency graph with coupling metrics
- `evolution-timeline.md` — Architecture milestones and refactoring events
- `onboarding-guide.md` — New developer quick-start guide
- `decision-log.md` — Key architectural decisions with commit evidence
- `hotspot-report.md` — High-churn files and complexity hotspots

### JSON mode
- `analysis.json` — Machine-readable full analysis data

## Example Output

```markdown
# Architecture Overview

**Repository:** `/home/user/myproject`
**Overall Risk:** MEDIUM

| Metric | Value |
|--------|-------|
| Python Files | 47 |
| Classes | 23 |
| Functions | 186 |
| Circular Dependencies | 1 |

## Modules

| Module | Purpose | Risk | Complexity | Churn |
|--------|---------|------|-----------|-------|
| `payment` | Payment processing service | 🔴 high | 245.3 | 12.5 |
| `auth` | Authentication & authorization | 🟡 medium | 156.8 | 8.2 |
| `models` | Data models | 🟢 low | 45.2 | 2.1 |
```

## How It Works

1. **Scan**: Parses Python source files using `ast` module, extracting modules, classes, functions, imports, and design patterns
2. **Mine**: Runs `git log`, `git blame`, and `git diff` commands to trace full history of every file and function
3. **Link**: Parses PR/issue references (`#123`, `PR-456`, `PROJ-789`) from commit messages to group related changes into decision chains
4. **Reason**: Cross-references code structure with git history to infer module purpose, assess risk, and identify architectural evolution
5. **Generate**: Produces structured Markdown documentation with Mermaid diagrams

## Design Patterns Detected

- Singleton
- Factory
- Strategy
- Observer
- Builder
- Decorator
- Adapter

## Requirements

- Python 3.10+
- `click` (CLI framework)
- `git` (on PATH)
- Optional: `openai` (for LLM-powered queries)

## License

MIT
