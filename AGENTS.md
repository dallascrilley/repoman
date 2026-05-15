# Project Instructions

This file provides context for AI assistants working on this project.

## MANDATORY: Use td for Task Management

Run `td usage --new-session` at conversation start (or after `/clear`). This tells you what to work on next.

Sessions are automatic (based on terminal/agent context). Optional:
- `td session "name"` to label the current session
- `td session --new` to force a new session in the same context

Use `td usage -q` after first read.

## Overview

**Tech Debt Scanner** is a CLI tool that scans codebases for technical debt across six categories:
code, architecture, testing, documentation, infrastructure, and agent-native. It produces a
1000-point debt score with letter grades, remediation roadmaps with ROI estimates, and historical
trend tracking.

## Project Type: Python

### Commands
- Install: `pip install -e .`
- Test: `pytest`
- Format: `black .`
- Lint: `ruff check .`

### Version Control
This project uses Git. See .gitignore for excluded files.

## Architecture

### Directory Structure

```
tech_debt_scanner/
  __init__.py          # Public API exports
  cli.py               # argparse CLI entry point (tech-debt-scan, tds)
  config.py            # ScannerConfig dataclass + YAML loading
  core.py              # TechDebtScanner orchestrator — the pipeline
  models.py            # DebtFinding, DebtScore, ScanResult dataclasses
  baseline.py          # Baseline file load/save and diff lifecycle
  suppressions.py      # SuppressionManager + inline comment parsing
  dedupe.py            # Cross-scanner finding deduplication
  work_packets.py      # Group findings into actionable work packets
  report_differ.py     # JSON report A/B diff classifier
  scanners/
    base.py            # Abstract BaseScanner (name, category, _next_id)
    code_debt.py             # Duplication, complexity, structure, code smells
    architecture_debt.py     # Dependencies, design flaws, tech debt, imports
    testing_debt.py          # Coverage, missing tests, test quality, test ratio
    documentation_debt.py    # Project docs, inline docs, API docs
    infrastructure_debt.py   # CI/CD, deployment, monitoring, security
    agent_native_debt.py     # Agent-readiness, AI tooling, mobile checks
  analyzers/
    impact.py          # ImpactAnalyzer — scores, costs, ROI, roadmap, debt score
    forecast.py        # Debt trajectory forecasting and remediation capacity
  reporters/
    console.py             # Rich terminal output (tables, panels)
    json_reporter.py       # Structured JSON output
    markdown.py            # Full Markdown report
    ndjson_reporter.py     # Streaming NDJSON for hooks/agents
    pr_review.py           # Concise PR comment Markdown
    github_issue_packets.py# Issue-ready Markdown packets
    cost_basis_text.py     # Shared cost-basis explanations
  utils/
    file_utils.py              # FileCollector, LanguageDetector, read_file_lines
    git_utils.py               # GitAnalyzer (churn, blame, historical trends)
    metrics.py                 # Complexity, duplication, nesting, scoring
    remediation_suggestions.py # Suggested change generators
```

### Pipeline (in `core.py`)

1. **File collection** — `FileCollector` walks `include_dirs`, filters by extension, skips `exclude_dirs` (any matching path segment, e.g. `artifacts/` anywhere). Merge more dirs with `--exclude-dirs`. If no paths match and the project root was not already included, it scans the project root once and records a note on `ScanResult.scan_notes` (console / JSON / Markdown / NDJSON).
2. **Line counting** — reads every file to count total lines
3. **Parallel scanning** — all enabled scanners run on the file list, findings aggregated
4. **History loading** — previous scan results from `debt_history.json`
5. **Impact analysis** — enriches findings with impact scores, annual cost, ROI
6. **Score calculation** — 1000-point scale normalized by project size (log2)
7. **Trend projection** — projects debt score forward 4 quarters
8. **History saving** — appends current scan to history file
9. **Reporting** — console (Rich), JSON, and/or Markdown output

### Key Models (`models.py`)

- **`DebtFinding`** — one issue with category, subcategory, severity, location, metrics, remediation, cost/ROI
- **`Severity`** — enum: critical (100), high (50), medium (20), low (5) — with weights and emoji
- **`DebtCategory`** — enum: code, architecture, testing, documentation, infrastructure, agent_native
- **`DebtSubcategory`** — enum mapping to each category's sub-types
- **`DebtScore`** — total 0-1000, per-category scores, delta from previous, letter grade (A-F)
- **`ScanResult`** — project name, findings list, score, quick wins, roadmap, history, trend

### Confidence tiers (`DebtFinding.confidence_tier`)

Numeric **`confidence`** (0.0–1.0) drives both **`confidence_label`** (human-facing `high` / `medium` / `low`) and **`confidence_tier`** (machine-facing `strong` / `moderate` / `heuristic`). Breakpoints align:

| Tier | When | Same band as label |
|------|------|--------------------|
| `strong` | `confidence ≥ 0.9` | `high` |
| `moderate` | `0.6 ≤ confidence < 0.9` | `medium` |
| `heuristic` | `confidence < 0.6` | `low` |

JSON / NDJSON findings and roadmap items include **`confidence_tier`** for agents and CI consumers. Detector-specific overrides can still adjust **`confidence`** (e.g. low-signal downgrades); the tier recomputes from the final value.

### Scanner Pattern

All scanners inherit from `BaseScanner` and implement:
```python
def scan(self, files: list[Path]) -> list[DebtFinding]
```
Scanners use `self._next_id()` for unique finding IDs and `self.config` for thresholds.
They're registered in `TechDebtScanner.__init__` via `config.scanners_enabled` toggles.

### Configuration System

- `ScannerConfig` is a dataclass hierarchy with nested `ThresholdConfig`, `ImpactConfig`, `GatesConfig`
- Loaded from YAML via `ScannerConfig.from_yaml(path)` which does deep dataclass merging
- CLI flags override config values in `cli.py`
- Default config at project root: `config.yaml`

### Scoring Model

- Starts at 1000 (clean), deducts severity-weighted points per finding
- Normalized by `max(log2(total_lines), 1.0)` — larger projects get more deduction budget
- Per-category cap of 200 points (6 categories × 200 = 1200 max, but total is capped at 1000)
- Letter grades: A ≥ 900, B ≥ 800, C ≥ 700, D ≥ 600, F < 600

## Guidelines

- Follow existing code style and patterns
- Write tests for new functionality
- Keep changes focused and atomic
- Document public APIs
- Use `from __future__ import annotations` in all modules
- Use Python 3.10+ features (match/case, `X | None` unions, etc.)

## Adding a New Scanner

1. Create `tech_debt_scanner/scanners/new_debt.py`
2. Subclass `BaseScanner`, set `name` and `category`
3. Implement `scan(self, files) -> list[DebtFinding]`
4. Add category/subcategory enums to `models.py` if needed
5. Register in `core.py` `TechDebtScanner.__init__`
6. Add to `ScannerConfig.scanners_enabled` defaults in `config.py`
7. Add toggle to `config.yaml`

## Adding a New Reporter

1. Create `tech_debt_scanner/reporters/new_format.py`
2. Implement a class with `report(result: ScanResult, output_path: Path | None) -> str`
3. Register in `core.py` `TechDebtScanner.__init__` and `report()` method
4. Add format name to `cli.py` argparse `--format` choices
5. Add to `ScannerConfig.output_formats` default

## Testing

- Framework: pytest
- Run: `pytest` (from project root)
- Coverage: `pytest --cov=tech_debt_scanner`
- Pattern: test files follow `test_*.py` naming in a `tests/` directory
- Mock external tools (radon, lizard, gitpython) rather than invoking them

## Key Dependencies

| Package | Purpose |
|---------|---------|
| pyyaml | Configuration file parsing |
| rich | Terminal output formatting |
| gitpython | Git history analysis (churn, blame) |
| radon | Python complexity analysis |
| lizard | Multi-language complexity analysis |
| packaging | Version parsing for dependency checks |

## Output

Reports land in `tech_debt_reports/` by default, with timestamped filenames:
- `debt_report_YYYY-MM-DD_HH-MM-SS.json`
- `debt_report_YYYY-MM-DD_HH-MM-SS.md`
- `debt_history.json` — cumulative scan history for trend tracking

## CI Mode

Run with `--ci` for gated CI (YAML `gates:`). Total debt score must be **≥** `gates.max_debt_score`; counts must not exceed `max_critical_items` / `max_high_items` (see `TechDebtScanner.check_gates`).
- Exits **0** on pass, **1** on gate failure; **130** on `KeyboardInterrupt`.
- **`--fail-on-critical`**: only runs when **`--ci` is not used** (CLI exits immediately after the CI gate branch). For “zero critical” in CI, set `gates.max_critical_items: 0`.
- **`--baseline --ci`:** gates apply to **new** findings after baseline diff.
- **`--fail-on-low-signal`:** optional; exits when `scan_quality` is `low` (bad scope / coverage). Runs **before** YAML gates. **`--ci` without this flag still passes** if gates pass even when quality is low — add both flags to enforce scope + gates. See `docs/solutions/ci-semantics-low-signal-vs-ci.md`.

Full cookbook (three policy profiles + exit codes + examples): `README.md` → **CI Mode** / **CI policy profiles**.

## Finding Fingerprint Schema

Every `DebtFinding` carries a stable `fingerprint` for cross-scan identity. This enables
baselines, diffs, and trend tracking that survive line-number churn and re-scan ordering.

**Format:** `v1:{scanner}:{rule}:{subcategory}:{path_hash}:{symbol_hash}`

| Component | Description |
|-----------|-------------|
| `v1` | Schema version prefix |
| `scanner` | Scanner name (e.g. `code_debt`) |
| `rule` | Detection rule id (e.g. `high-complexity`, `missing-readme`) |
| `subcategory` | `DebtSubcategory` value (e.g. `complexity`, `missing_docs`) |
| `path_hash` | Truncated SHA-256 of normalized relative path (8 hex chars; empty for project-wide) |
| `symbol_hash` | Truncated SHA-256 of function/class/module name (empty for file-level) |

**Design decisions:**
- Findings track by path; a renamed file produces a new fingerprint. Diff tools may apply
  git rename detection as an optional fuzzy-match pass.
- Collision probability ≈ 10⁻¹¹ for 10⁵ findings (64-bit hash space).
- The `rule` field is populated by the canonical `BaseScanner._make_finding()` factory.
- JSON and Markdown reporters MUST include `fingerprint` and `rule` in output.

**Adding a rule to a new scanner:** Use `self._make_finding(rule="...", ...)` instead of
constructing `DebtFinding` directly. The factory assigns `id`, `scanner`, and `fingerprint`
automatically.

## Baseline File Format (td-c6a111)

The baseline records accepted (known) debt so CI can block only new or worsened findings.

**File:** `.tds-baseline.json` in the project root.

**Schema:**
```json
{
  "format": "tds-baseline",
  "version": 1,
  "created_at": "<iso8601>",
  "updated_at": "<iso8601>",
  "project_name": "my-project",
  "scanner_version": "1.0.0",
  "fingerprint_schema_version": 1,
  "findings": {
    "<fingerprint>": {
      "rule": "high-complexity",
      "category": "code",
      "subcategory": "complexity",
      "severity": "high",
      "title": "High complexity: my_func() has CC=25",
      "file_path": "src/main.py",
      "symbol": "my_func",
      "accepted_at": "2026-05-07T12:00:00Z",
      "scanner_version": "1.0.0"
    }
  },
  "stats": {
    "total_accepted": 45,
    "by_category": {"code": 20, ...},
    "by_severity": {"critical": 2, ...}
  }
}
```

**Lifecycle:**

| Command | Operation |
|---------|-----------|
| `--baseline-create` | Scan and capture all current findings as accepted |
| `--baseline` | CI mode: scan, diff against baseline, only new findings are violations |
| `--baseline-update` | Add newly reviewed findings to baseline |
| `--baseline-prune` | Remove stale entries no longer present in scans |

**Key behaviors:**
- **New findings**: Not in baseline → counted as violations (blocks CI)
- **Matched findings**: In both baseline and scan → silently accepted (existing debt)
- **Resolved findings**: In baseline but absent from scan → auto-resolved (good)
- **Stale entries**: Prune removes baseline entries for findings that no longer exist
- **Scanner version**: When scanner version changes, matched entries with old versions are flagged for re-review
- **Non-blocking existing debt**: Existing debt (matched by fingerprint) passes CI gates regardless of severity

## Precommit Mode (td-4bc82c)

Run with `--precommit` for a fast, agent-optimized scan designed for pre-commit hooks and LLM consumption:

- **Scope**: Only changed/staged files are scanned (uses GitPython)
- **Speed**: Skips history I/O, trend projection, and work-packet generation
- **Output**: Defaults to `ndjson` — one compact JSON object per line, stream-parseable

### CLI Examples

```bash
# Scan staged files only (default)
tech-debt-scan --precommit

# Scan unstaged changes
tech-debt-scan --precommit --precommit-scope unstaged

# Scan all changes (staged + unstaged)
tech-debt-scan --precommit --precommit-scope all

# Precommit with baseline diff — only new findings
tech-debt-scan --precommit --baseline

# Output compact NDJSON to stdout-friendly path
tech-debt-scan --precommit --format ndjson --output-dir /tmp
```

### Pre-commit Hook Example

Add to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: local
    hooks:
      - id: tech-debt-scan
        name: Tech Debt Scan
        entry: tech-debt-scan --precommit --baseline --format ndjson
        language: system
        pass_filenames: false
        stages: [pre-commit]
```

Or a minimal shell hook:

```bash
#!/bin/sh
# .git/hooks/pre-commit
tech-debt-scan --precommit --baseline --format ndjson
```

### NDJSON Output Format

```ndjson
{"type":"summary","project":"my-project","findings":2,"critical":0,"high":1,"medium":1,"low":0,"score":920,"grade":"A","files_scanned":3}
{"type":"finding","fingerprint":"v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8","rule":"high-complexity","severity":"high","category":"code","title":"High complexity: process() has CC=18","file":"src/main.py","line":42,"remediation":"Extract helper functions to reduce cyclomatic complexity","confidence":0.92}
```

## Suppressions (td-f7eb39)

Accountable, time-bounded exceptions for individual findings. Suppressions are stored in `.tds-suppressions.json` (or a custom path) and keyed by stable fingerprint.

### CLI Commands

```bash
# Suppress a finding by fingerprint
tech-debt-scan --suppress <fingerprint> --reason "Legacy code" --owner "team-platform"

# Suppress with expiry
tech-debt-scan --suppress <fingerprint> --reason "Known issue" --expiry 2026-12-31

# Remove a suppression
tech-debt-scan --unsuppress <fingerprint>

# Scan showing suppressed findings in reports
tech-debt-scan --show-suppressed
```

### Inline Suppressions

Add a comment on the same line as the finding:

```python
def legacy_function():  # tds-suppress: will be replaced in Q3
    ...
```

```javascript
const oldApi = fetch('/v1'); // tds-suppress: deprecated but still used by mobile clients
```

Supported comment styles: `#`, `//`, `/* */`, `<!-- -->`.

### Behavior Modes

| Mode | Effect |
|---|---|
| `omit` (default) | Suppressed findings are hidden from results entirely |
| `downgrade` | Suppressed findings stay but become advisory (low confidence) |

Set in `config.yaml` under `suppressions.behavior`.

### Suppression File Format

```json
{
  "format": "tds-suppressions",
  "version": 1,
  "suppressions": {
    "v1:code_debt:...": {
      "reason": "Legacy code",
      "owner": "team-platform",
      "expiry": "2026-09-01T00:00:00Z",
      "created_at": "2026-05-01T00:00:00Z",
      "last_seen": "2026-05-13T00:00:00Z",
      "review_status": "accepted"
    }
  }
}
```

### Key Behaviors

- **Expiry**: Expired suppressions re-emerge automatically (findings are no longer hidden)
- **Stale detection**: Suppressions not seen in >90 days are flagged as stale in reports
- **Last seen**: Updated automatically on every scan that matches the fingerprint
- **Inline vs file**: Inline comments are extracted during scanning and treated the same as file-based suppressions

## PR Review Mode (td-75d93a)

Scan changed files in a pull request, diff against baseline, and emit a concise Markdown comment suitable for GitHub.

### Usage

```bash
# Run in PR review mode — outputs a GitHub-ready Markdown comment
tech-debt-scan --pr-review

# Pipe into GitHub CLI
tech-debt-scan --pr-review | gh pr comment --body-file -
```

### What it does

1. Scans all changed files (staged + unstaged)
2. Runs baseline diff — only **new** findings are reported
3. Outputs a concise Markdown comment to stdout
4. Exit code is non-zero if new critical/high findings exist

### Output format

```markdown
## 🔍 Tech Debt Scan — PR Review

⚠️ **3 new finding(s)** detected in changed files.

- 🔴 **1** critical
- 🟠 **2** high

### Actionable Findings
**[CRITICAL]** High complexity: process() has CC=25
- **Location:** `src/main.py:42`
- **Rule:** `high-complexity`
- **Remediation:** Extract helper functions to reduce cyclomatic complexity
- **Fingerprint:** `v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8`

---
*If a finding is a false positive or intentionally accepted, suppress it with:*
```bash
tech-debt-scan --suppress <fingerprint> --reason 'Why this is OK'
```
*Or add an inline comment on the finding's line:* `# tds-suppress: reason`
```

### GitHub Actions Example

```yaml
name: Tech Debt PR Review
on: [pull_request]
jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: pip install -e .
      - run: tech-debt-scan --pr-review >> comment.md
      - uses: actions/github-script@v7
        with:
          script: |
            const fs = require('fs');
            const body = fs.readFileSync('comment.md', 'utf8');
            github.rest.issues.createComment({
              issue_number: context.issue.number,
              owner: context.repo.owner,
              repo: context.repo.repo,
              body: body
            });
```

## Explain Command (td-e65a42)

Print detailed detector evidence, remediation, risk, ROI, and verification advice for a single finding.

### Usage

```bash
# Explain by finding ID
tech-debt-scan --explain f-1234

# Explain by fingerprint (stable across scans)
tech-debt-scan --explain v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8
```

### Output

```
============================================================
  FINDING EXPLANATION
============================================================

  ID:          f-42
  Fingerprint: v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8
  Title:       High complexity: process() has CC=25
  Severity:    HIGH
  Category:    code
  Subcategory: complexity
  Rule:        high-complexity
  Location:    src/main.py:42

  Description:
    Cyclomatic complexity exceeds threshold.

  Evidence:
    • CC=25 detected by radon
    • Nested depth=4

  Metrics:
    • complexity: 25
    • nested_depth: 4

  Impact & Cost:
    Impact Score:   8.5
    Annual Cost:    $5,000
    Effort:         4.0 hours
    ROI:            2.0 months
    Confidence:     92% (high)

  Remediation:
    Extract helper functions.

  Verification Steps:
    1. Re-run the scanner after applying the fix
    2. Confirm the finding no longer appears in the report
    3. Run existing tests to ensure no regressions
    4. Review src/main.py for similar patterns

  Suppress (if false positive):
    tech-debt-scan --suppress v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8
      --reason 'Why this is acceptable'
```

## Debt Forecast & Budget (td-0b0992)

The scanner projects future debt scores, predicts threshold crossings, and estimates remediation capacity needed to stay healthy.

### How it works

After each scan, historical data is used to compute:

1. **Trend** — average score delta across past scans
2. **Projections** — estimated scores for the next 4 quarters
3. **Threshold crossings** — predicted dates when grade drops below A/B/C/D
4. **Remediation capacity** — hours per week/month needed to reverse or stabilize trend
5. **Churn context** — git commit/file velocity as a risk multiplier

### Requirements

Forecasting activates automatically when `debt_history.json` contains ≥2 entries. Run scans regularly (e.g., weekly in CI) to build a reliable trend.

### Example output (Markdown)

```markdown
## 📈 Debt Forecast & Budget

**Trend:** worsening
**Average delta:** -12.3 points per scan

| Quarter | Projected Score |
|---------|-----------------|
| Q1 | 775 (C) |
| Q2 | 738 (C) |
| Q3 | 701 (C) |
| Q4 | 664 (D) |

### Remediation Capacity Needed

| Period | Hours |
|--------|-------|
| Weekly | 6.5h |
| Monthly | 26.0h |
| Quarterly | 78.0h |

### ⚠️ Threshold Crossings

| Grade | Threshold | Projected Quarter | Risk |
|-------|-----------|-------------------|------|
| B | 800 | Q1 | high |
| C | 700 | Q3 | medium |

### Assumptions

- Trend based on 4 historical scans (avg delta: -12.3 points per scan).
- Threshold crossing estimates assume linear continuation of trend.
- Churn rate: 45.2 commits/month, 18.3 files/month.
- Capacity estimates assume average remediation effort per finding (3.5h) and churn-adjusted velocity.
```

## Important Notes

- Scanners are designed to be resilient — one failing scanner logs a warning but doesn't block the pipeline
- Language detection is extension-based (see `file_utils.py` `EXTENSION_LANG_MAP`)
- Duplicate detection uses normalized-line hashing with similarity thresholds
- Git analysis requires `gitpython` and a valid git repository
- The Rich library is optional for console output — there's a plain-text fallback
