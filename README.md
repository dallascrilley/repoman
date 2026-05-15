# Tech Debt Scanner

[![CI](https://img.shields.io/github/actions/workflow/status/DallasCrilleyMarTech/tech-debt-scanner/ci.yml?branch=main)](https://github.com/DallasCrilleyMarTech/tech-debt-scanner/actions)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> A comprehensive CLI tool that scans codebases for technical debt, produces a 1000-point score with letter grades, and generates prioritized remediation roadmaps with ROI estimates.

## Features

- **1000-Point Debt Score** — Letter grades (A–F) normalized by project size with per-category breakdowns
- **Six Debt Categories** — Code, Architecture, Testing, Documentation, Infrastructure, and Agent Native
- **Multiple Output Formats** — Rich console tables, JSON, Markdown reports, and NDJSON for precommit hooks
- **Historical Trend Tracking** — Automatic debt history with 4-quarter projection and capacity planning
- **Baseline Management** — Accept known debt, diff against baselines in CI, prune stale entries
- **Suppressions** — File-based and inline-comment suppressions with owners, expiry, and stale detection
- **Precommit & PR Review Modes** — Scan only changed files, output compact NDJSON, or generate GitHub PR comments
- **Explain Command** — Deep-dive into any single finding with evidence, risk, and verification steps
- **Quick Wins & Roadmaps** — Auto-identify high-impact, low-effort fixes with ROI calculations
- **Stable Fingerprints** — Cross-scan identity for every finding enables baselines, diffs, and trend tracking

## Installation

Install from source:

```bash
git clone https://github.com/DallasCrilleyMarTech/tech-debt-scanner.git
cd tech-debt-scanner
pip install -e ".[dev]"
```

Requires Python 3.10+. Release history: [CHANGELOG.md](CHANGELOG.md).

## Quick Start

```bash
# Scan the current directory
tech-debt-scan

# Scan a specific project
tech-debt-scan --project-root ./myapp

# Output as JSON
tech-debt-scan --format json

# Open-in-browser HTML report (self-contained, no external assets)
tech-debt-scan --format html

# Optional: LLM polish + bogus-filter pass (requires GOOGLE_API_KEY)
#   - tightens prose on critical/high findings
#   - flags severity/impact mismatches and hides them from human reports
#     (the LLM cannot fabricate severity, paths, line numbers, or costs —
#     it can only mark a finding as bogus and explain why)
#   - filtered findings are written to debt_report_<ts>.llm_filtered.jsonl
#     with the model's reason for audit
#   - JSON / NDJSON outputs stay raw and untouched
#   pip install "tech-debt-scanner[llm]"
#   export GOOGLE_API_KEY=...
tech-debt-scan --llm-polish --llm-model gemini-3.1-flash

# Export issue-ready Markdown packets from the current scan
tech-debt-scan --format github-issues

# Run in CI mode with quality gates (see "CI policy profiles" below)
tech-debt-scan --ci

# Standalone: fail if any critical findings (not combined with --ci; see docs)
tech-debt-scan --fail-on-critical
```

### Example Output

```
╭──────────────────────────────────────────────────────────────────────────────╮
│                     Tech Debt Scanner — Analysis Report                      │
│                          Project: my-project                                 │
╰──────────────────────────────────────────────────────────────────────────────╯
╭──────────────────────────────────────────────────────────────────────────────╮
│                   DEBT SCORE: 850 / 1000  [B] — Good                         │
╰──────────────────────────────────────────────────────────────────────────────╯

                               Category Breakdown
╭───────────────┬───────┬──────────┬──────┬────────┬─────┬──────────┬──────────╮
│ Category      │ Items │ Critical │ High │ Medium │ Low │ Advisory │    Score │
├───────────────┼───────┼──────────┼──────┼────────┼─────┼──────────┼──────────┤
│ Code          │    12 │        1 │    3 │      5 │   3 │        - │  156/200 │
│ Architecture  │     5 │        0 │    2 │      2 │   1 │        - │  178/200 │
│ Testing       │     8 │        0 │    2 │      3 │   3 │        - │  172/200 │
│ Documentation │     3 │        0 │    1 │      1 │   1 │        - │  189/200 │
│ Infrastructu… │     4 │        0 │    1 │      2 │   1 │        - │  185/200 │
│ Agent Native  │     3 │        0 │    1 │      1 │   1 │        - │  189/200 │
│ TOTAL         │    35 │        1 │   10 │     14 │  10 │        - │ 850/1000 │
╰───────────────┴───────┴──────────┴──────┴────────┴─────┴──────────┴──────────╯
```

## Usage

### Basic Scanning

```bash
# Default scan (console output)
tech-debt-scan

# Scan with custom config
tech-debt-scan --config my-config.yaml

# Scan specific directories only
tech-debt-scan --include-dirs src app

# Multiple output formats
tech-debt-scan --format console --format json

# Custom output directory
tech-debt-scan --output-dir ./reports
```

### CI Mode

Run with `--ci` to enforce quality gates from `config.yaml` under `gates:` (debt score floor, max critical, max high):

```bash
tech-debt-scan --ci
```

**`--ci` and `--fail-on-critical`:** Do not rely on both together. After a scan, `--ci` runs first and calls `sys.exit(0)` when gates pass or `sys.exit(1)` when they fail, so `--fail-on-critical` is never evaluated in the same invocation. For “zero critical” in CI, set `gates.max_critical_items: 0` (and tune `max_high_items` / `max_debt_score`). Use `tech-debt-scan --fail-on-critical` **without** `--ci` when you only want a simple “any critical → exit 1” check and are not using YAML gates.

Use `--fail-on-low-signal` when you want CI to **reject low-signal scans** (e.g. zero files scanned, or coverage below `scan_quality.*` in `config.yaml`). **That flag is independent of `--ci`: `--ci` evaluates YAML gates only; it does not exit on low `scan_quality` unless you also pass `--fail-on-low-signal`.** Evaluation order: low-signal check runs first, then YAML gates. See `docs/solutions/ci-semantics-low-signal-vs-ci.md`.

```bash
tech-debt-scan --ci --fail-on-low-signal
```

**Low-signal file findings:** When `scan_quality` is `LOW` (narrow corpus, inferred roots, or similar), detectors that need file context are capped to **advisory confidence** (~0.55) so scores stay defensible in JSON/console. Prefer fixing `target.include_dirs` / `--include-dirs`; use **`--trust-low-signal-findings`** or YAML `trust_low_signal_findings: true` to keep full confidence on sparse runs.

**No files scanned:** JSON and NDJSON set **`score_status: not_applicable`**, **`debt_score.total: null`**, grade **`NA`**, and **`--ci`** gates fail until scope matches real sources.

**Bootstrap `config.yaml`:** Print suggested roots from markers (`go.mod`, `Package.swift`, `pyproject.toml`, …); optional excludes as comments when noisy dirs exist at repo root:

```bash
tech-debt-scan --init-config --project-root .
tech-debt-scan --init-config --project-root . --write-init-config tds-scope-hint.yaml
```

**Brownfield migration:** Ordered rollout, rollback, and a recorded dry run for this repo are in [docs/migration-existing-repos.md](docs/migration-existing-repos.md).

### Scan scope (`target.include_dirs`)

Default `include_dirs` (`src`, `lib`, `app`) may not match flat Python packages, nested `cmd/internal` Go trees, or lone `src/` TypeScript apps. If nothing matches, the collector infers roots (Python packages, workspace hints, monorepo guardrails) and annotates `scan_notes`. **Declare real roots explicitly** for stable CI: set `target.include_dirs` in `config.yaml` or pass `--include-dirs`. Commented examples live in the root `config.yaml` under `target:` and `scan_quality:`. See [CONTRIBUTING.md](CONTRIBUTING.md) for default-behavior change notes.

**Source coverage fields:** `candidate_source_files` and `source_coverage_pct` measure scan breadth **relative to the candidate set the collector chose** (configured paths or inferred trees). When configured `include_dirs` match sources directly, candidates equal files scanned (100%). They are **not** “fraction of entire repo” unless the collector fell back to a project-wide candidate walk — see `scan_notes` and console **Scan health** for context.

#### Exit codes

| Code | When |
|------|------|
| `0` | Success: scan finished and no enabled check failed (including CI gates passing when `--ci` is set). |
| `1` | Scan error, low-signal failure (`--fail-on-low-signal`), CI gate failure (`--ci`), or any critical findings (`--fail-on-critical` without `--ci`). |
| `130` | Interrupted (Ctrl+C / `KeyboardInterrupt`). |

#### CI policy profiles

Pick one profile and tune `gates:` to match team expectations.

**1 — Strict (greenfield / high bar)**

- **Intent:** CI must fail if the scan is weak *or* gates fail.
- **Command:**

```bash
tech-debt-scan --ci --fail-on-low-signal
```

- **Gates (example):** require a high score floor and no critical items.

```yaml
gates:
  max_debt_score: 800   # total score must be >= this value
  max_critical_items: 0
  max_high_items: 5
```

**2 — Balanced (default-style gates)**

- **Intent:** Trust file collection and coverage; enforce only numeric gates.
- **Command:**

```bash
tech-debt-scan --ci
```

- **Gates:** Adjust `max_debt_score`, `max_critical_items`, and `max_high_items` to your baseline (see root [`config.yaml`](config.yaml) defaults).

**3 — Baseline-backed (legacy / brownfield)**

- **Intent:** Known debt is recorded; CI blocks **new** violations only. With `--baseline`, gate counts apply to the diff result (new findings), not the full raw scan.
- **Command:**

```bash
tech-debt-scan --baseline --ci
# optional: also fail on empty / low-coverage scans
tech-debt-scan --baseline --ci --fail-on-low-signal
```

- **Setup:** Commit `.tds-baseline.json` from `tech-debt-scan --baseline-create` after review.

Copy-paste blocks above use the same CLI as local install; with `uv` from a checkout: `uv run tech-debt-scan ...`.

### Precommit Mode

Scan only changed/staged files for fast feedback:

```bash
# Scan staged files only
tech-debt-scan --precommit --precommit-scope staged

# Scan all changed files (staged + unstaged)
tech-debt-scan --precommit --precommit-scope all
```

Outputs compact NDJSON suitable for precommit hooks. Skips history and work-packet generation for speed.

### PR Review Mode

Generate a concise Markdown summary for GitHub PR comments:

```bash
tech-debt-scan --pr-review
```

This scans changed files, diffs against the baseline, and outputs a formatted comment showing only new or worsened findings.

### GitHub Issue Packets

Export issue-ready Markdown packets that can be pasted into GitHub issues or used with `gh-axi` later:

```bash
# Export issue packets for all generated work packets
tech-debt-scan --format github-issues

# Export only the packet(s) covering a specific finding id or fingerprint
tech-debt-scan --issue-target f-42
tech-debt-scan --issue-target v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8
```

The export includes labels, owner placeholders, evidence, remediation, ROI, acceptance criteria, and verification checklists.

### Explain a Finding

Get deep detail on any finding by ID or fingerprint:

```bash
tech-debt-scan --explain v1:code_debt:high-complexity:complexity:abc123:def456
tech-debt-scan --explain 42
```

### Baseline Management

Accept known debt and track only new issues:

```bash
# Create baseline from current scan
tech-debt-scan --baseline-create

# CI: only new findings are violations
tech-debt-scan --baseline --ci

# Update baseline with newly reviewed findings
tech-debt-scan --baseline-update

# Remove stale entries no longer in scans
tech-debt-scan --baseline-prune
```

### Suppressions

Suppress findings with accountability:

```bash
# Suppress a finding
tech-debt-scan --suppress <fingerprint> --reason "Legacy code, scheduled for Q3 rewrite" --owner "alice@example.com" --expiry 2026-09-01

# Remove suppression
tech-debt-scan --unsuppress <fingerprint>

# Show suppressed findings in reports
tech-debt-scan --show-suppressed
```

You can also suppress inline in source code:

```python
# tds-suppress: Legacy compatibility layer, remove in v2.0
def old_api_wrapper(...):
    ...
```

### Report Diffing

Compare two JSON reports to see what changed:

```bash
tech-debt-scan --diff report_a.json report_b.json
```

## Configuration

Create a `config.yaml` in your project root (see [`config.yaml`](config.yaml) for the full default):

Directory segments listed under `target.exclude_dirs` are skipped anywhere in the tree (not only at the top level). Defaults include `artifacts` and `.cache` so agent hubs (for example `~/.hub`) do not score duplicated skill copies. Override in YAML or merge more from the CLI:

```bash
tech-debt-scan --exclude-dirs intake_staging backup
```

```yaml
target:
  include_dirs:
    - "src"
    - "lib"
  exclude_dirs:
    - "node_modules"
    - "__pycache__"
    - ".venv"

scanners:
  code_debt:
    enabled: true
  architecture_debt:
    enabled: true
  testing_debt:
    enabled: true
  documentation_debt:
    enabled: true
  infrastructure_debt:
    enabled: true
  agent_native_debt:
    enabled: true

thresholds:
  complexity:
    max_per_function: 10
    nesting_depth_max: 3
  size:
    max_function_lines: 50
    max_file_lines: 1000

gates:
  max_debt_score: 700
  max_critical_items: 3
  max_high_items: 10

impact:
  developer_hourly_rate: 150
```

## CI/CD Integration

### GitHub Actions

```yaml
name: Tech Debt Scan

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -e ".[dev]"
      # --fail-on-critical is not evaluated when --ci is set; use gates.max_critical_items in config.yaml
      - run: tech-debt-scan --ci
```

### Pre-commit Hook

```yaml
# .pre-commit-config.yaml
repos:
  - repo: local
    hooks:
      - id: tech-debt-scan
        name: Tech Debt Scan
        entry: tech-debt-scan
        args: ["--precommit", "--precommit-scope", "staged"]
        language: system
        pass_filenames: false
```

## Project Structure

```
tech_debt_scanner/
  cli.py               # argparse CLI entry point
  core.py              # TechDebtScanner orchestrator
  models.py            # DebtFinding, DebtScore, ScanResult, etc.
  config.py            # ScannerConfig + YAML loading
  baseline.py          # Baseline file management
  suppressions.py      # Suppression manager + inline parsing
  dedupe.py            # Cross-scanner finding deduplication
  work_packets.py      # Group findings into actionable work packets
  report_differ.py     # JSON report A/B diff classifier
  scanners/
    base.py            # Abstract BaseScanner
    code_debt.py       # Duplication, complexity, code smells
    architecture_debt.py    # Dependencies, design flaws
    testing_debt.py         # Coverage, missing tests
    documentation_debt.py   # Project docs, inline docs
    infrastructure_debt.py  # CI/CD, deployment, security
    agent_native_debt.py    # Agent-readiness, AI tooling
  analyzers/
    impact.py          # Scoring, ROI, roadmap generation
    forecast.py        # Debt trajectory forecasting
  reporters/
    console.py             # Rich terminal output
    json_reporter.py       # Structured JSON output
    markdown.py            # Full Markdown reports
    ndjson_reporter.py     # Streaming NDJSON for hooks/agents
    pr_review.py           # Concise PR comment Markdown
    github_issue_packets.py# Issue-ready Markdown packets
    cost_basis_text.py     # Shared cost-basis explanations
  utils/
    file_utils.py             # File collection + language detection
    git_utils.py              # Git history analysis
    metrics.py                # Complexity, duplication, scoring
    remediation_suggestions.py# Suggested change generators
```

## Development

```bash
# Install in editable mode
pip install -e .

# Run tests
pytest

# Run with coverage
pytest --cov=tech_debt_scanner

# Format code
black .

# Lint
ruff check .

# Self-scan
 tech-debt-scan
```

## How Scoring Works

- **Starts at 1000** (perfect score)
- **Deducts** severity-weighted points per finding (critical=100, high=50, medium=20, low=5)
- **Normalized** by project size: `max(log2(total_lines), 1.0)` — larger projects get a proportional budget
- **Per-category cap:** 200 points each (6 categories × 200 = 1200 max, but total is capped at 1000)
- **Letter grades:** A ≥ 900, B ≥ 800, C ≥ 700, D ≥ 600, F < 600

## License

MIT © Tech Debt Scanner Team
