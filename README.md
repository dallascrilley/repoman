<h1 align="center">
  <img src="docs/brand/variants/repoman-lockup.png" alt="RepoMan — Grade the debt. Price the paydown." width="640">
</h1>

[![CI](https://img.shields.io/github/actions/workflow/status/dallascrilley/repoman/ci.yml?branch=main)](https://github.com/dallascrilley/repoman/actions)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Point it at a repository and it returns a letter grade, a per-category
breakdown, and a costed remediation roadmap.

The demo below is deliberately the least flattering scan available: RepoMan
grading its own repository, on 2026-08-11, abridged to the headline panels,
every number unedited. A debt tool that flatters its author cannot be trusted
on your codebase, so the F is the first receipt that this one does not. Scores
are for tracking one repository over time; comparing them across repositories
is not supported.

```
╭──────────────────────────────────────────────────────────────────────────────────────╮
│                             RepoMan — Analysis Report                              │
│  Grade/debt computed from 44 scanned file(s) vs 44 candidate-eligible files (100.0%  │
│                      coverage); inferred/discovered roots: no.                       │
│                                  Project: repoman                                  │
│              Scanned: 44 files, Candidates: 44 files, Coverage: 100.0%               │
│                                Lines: 15,518 in 1.2s                                 │
│                                  Scan quality: HIGH                                  │
╰──────────────────────────────────────────────────────────────────────────────────────╯
╭──────────────────────────────────────────────────────────────────────────────────────╮
│                         DEBT SCORE: 477 / 1000  [F] — Severe                         │
╰──────────────────────────────────────────────────────────────────────────────────────╯
                               Category Breakdown
╭────────────────┬───────┬──────────┬──────┬────────┬─────┬──────────┬──────────╮
│ Category       │ Items │ Critical │ High │ Medium │ Low │ Advisory │    Score │
├────────────────┼───────┼──────────┼──────┼────────┼─────┼──────────┼──────────┤
│ Code           │   253 │       11 │   38 │    188 │  16 │        - │    0/200 │
│ Architecture   │     4 │        0 │    0 │      4 │   0 │        - │  195/200 │
│ Testing        │     2 │        1 │    0 │      1 │   0 │        - │  192/200 │
│ Documentation  │     0 │        0 │    0 │      0 │   0 │        - │  200/200 │
│ Infrastructure │     2 │        0 │    0 │      1 │   1 │        - │  199/200 │
│ Agent Native   │    12 │        0 │    2 │      5 │   5 │        1 │  185/200 │
│ TOTAL          │   273 │       12 │   40 │    199 │  22 │        1 │ 477/1000 │
╰────────────────┴───────┴──────────┴──────┴────────┴─────┴──────────┴──────────╯

                       📋 Remediation Roadmap
╭─────────────┬───────┬────────────────────┬────────────────────────╮
│ Phase       │ Items │ Total Effort (hrs) │ Total Annual Cost      │
├─────────────┼───────┼────────────────────┼────────────────────────┤
│ Week 1-2    │ 99    │ 307                │ ≤$125,000* (raw $827k) │
│ Month 1-3   │ 90    │ 655 (raw 801)      │ ≤$125,000* (raw $770k) │
│ Quarter 2-4 │ 83    │ 320 (raw 895)      │ ≤$125,000* (raw $982k) │
╰─────────────┴───────┴────────────────────┴────────────────────────╯
```

Yes, RepoMan grades itself an F. The score is a designed scale rather than a
measurement of anything external, so the honest use of it is a trend line for
one repository, not a leaderboard across repositories.

The roadmap dollar and hour columns are estimates, not a finance system. Full
console and JSON reports attach a **cost basis** per finding (severity heuristic,
churn, and any manual metrics); see [Honest boundaries](#honest-boundaries) and
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) (impact and cost analysis). Treat
phase totals as relative ranking within one scan.

## Why I built it

Every debt conversation I have been in stalls at the same place. Everyone agrees
the codebase has problems, nobody can say how many, how bad, or what fixing them
buys. "Refactor the reporting module" does not survive contact with a roadmap
meeting; "43 findings in `repoman/utils/`, 289 hours, payback in 2 months"
does.

So RepoMan is built to produce numbers a skeptical reader can audit rather
than numbers that sound authoritative. Every finding carries a stable
fingerprint, a confidence tier, and the basis its cost estimate came from, and
the tool tells you when its own scan was too thin to trust.

## Install

RepoMan is not published to a package index. The PyPI names `repoman` and
`repoman-cli` belong to unrelated projects, so the installable package name
here is `repoman-debt`. The console script is `repoman`.

Preferred path ([uv](https://docs.astral.sh/uv/)):

```bash
git clone https://github.com/dallascrilley/repoman.git
cd repoman
uv sync --extra dev
```

Then run with `uv run repoman …`, or activate the environment uv creates.

pip still works if you prefer:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

Python 3.10 or newer. Release history is in [CHANGELOG.md](CHANGELOG.md).

## Quickstart

```bash
# Grade the current repository
repoman

# Grade another project
repoman --project-root ./myapp

# Machine-readable output for pipelines
repoman --format json

# Self-contained HTML report you can open in a browser
repoman --format html

# Suggest include_dirs for an unfamiliar repository
repoman --init-config --project-root .
```

Reports land in `repoman-reports/`. The console report is the full picture;
`--format json` and `--format ndjson` are the stable machine contracts.

If the first scan reports low coverage, RepoMan guessed your source roots
wrong. Set them explicitly:

```bash
repoman --include-dirs src lib
```

## The design decision worth stealing

RepoMan can optionally route finding prose through an LLM to tighten it, and
that LLM is structurally incapable of changing a number. The polisher returns a
`Judgment`, and the dataclass carries only `title`, `remediation`, `is_bogus`,
and `bogus_reason`. Severity, file paths, line numbers, costs, and fingerprints
are not fields on it, so a misbehaving model cannot fabricate them. The worst it
can do is flag a finding as bogus, and that flag is written to a sidecar
`.llm_filtered.jsonl` file with the model's stated reason, so the filtering is
auditable after the fact.

The contract is `Judgment` in
[`repoman/polishers/base.py`](repoman/polishers/base.py), and the pass runs
once before any reporter in [`repoman/core.py`](repoman/core.py).

The second decision that makes the rest work: findings are identified by a
semantic fingerprint derived from scanner, rule, subcategory, path, and symbol,
not by a sequential counter
([`compute_fingerprint`](repoman/models.py)). Fingerprints survive line-number
churn and re-scan ordering, which is what makes baselines, cross-scan diffs, and
trend tracking possible at all.

## What it scans

The score starts at 1000 and deducts severity-weighted points per finding,
normalized by project size. Each category can lose at most 200 points, and the
total is capped at 1000. Grades are A at 900 and above, then B at 800, C at 700,
D at 600, F below that — then a severity floor is applied on top of the score:
one or more critical findings caps the grade at C, five or more caps it at D,
and ten or more high-severity findings caps it at B. A small repo can score 900+
and still grade C because a single critical finding is present; the score tells
you how much debt there is, the floor keeps a high score from hiding a severe
finding.

| Category | Examples of what it flags |
|---|---|
| Code | Cyclomatic complexity, long functions, deep nesting, duplication, legacy patterns |
| Architecture | Import collisions, circular structure, module coupling |
| Testing | Missing tests, low test ratio, untested surfaces |
| Documentation | Missing or stale docs on public surfaces |
| Infrastructure | No CI, no dependency updates, no monitoring |
| Agent Native | Missing agent context files, swallowed errors, undiscoverable actions |

The Agent Native category is the unusual one. It scores how workable the
repository is for a coding agent: whether an `AGENTS.md` or `CLAUDE.md` exists,
whether errors are swallowed silently, whether the actions a newcomer needs are
discoverable.

## Working modes

### CI gates

`--ci` enforces the `gates:` block from `config.yaml` (score floor, max critical,
max high):

```bash
repoman --ci
```

`--ci` and `--fail-on-critical` do not compose. After a scan, `--ci` exits first,
so `--fail-on-critical` never runs in the same invocation. For zero-critical
enforcement, set `gates.max_critical_items: 0`. Use `--fail-on-critical` on its
own when you want a simple check and no YAML gates.

`--fail-on-low-signal` is independent of `--ci` and runs before it. It fails when
the scan itself was too thin to trust, for example zero files scanned or coverage
below `scan_quality.*`:

```bash
repoman --ci --fail-on-low-signal
```

Exit codes:

| Code | When |
|------|------|
| `0` | Scan finished and no enabled check failed |
| `1` | Scan error, low-signal failure, CI gate failure, or critical findings under `--fail-on-critical` |
| `130` | Interrupted |

Three profiles worth copying:

**Strict (greenfield).** CI fails if the scan is weak or the gates fail.

```bash
repoman --ci --fail-on-low-signal
```

```yaml
gates:
  max_debt_score: 800   # total score must be >= this value
  max_critical_items: 0
  max_high_items: 5
```

**Balanced.** Numeric gates only, tuned to your current baseline. `repoman --ci`.

**Baseline-backed (brownfield).** Known debt is recorded and CI blocks only new
violations. Gate counts apply to the diff, not the raw scan.

```bash
repoman --baseline-create   # review, then commit .repoman-baseline.json
repoman --baseline --ci
```

The ordered brownfield rollout, with rollback and a recorded dry run, is in
[docs/migration-existing-repos.md](docs/migration-existing-repos.md).

### Precommit

```bash
repoman --precommit --precommit-scope staged
```

Scans changed files only, emits compact NDJSON, and skips history and work-packet
generation for speed.

### PR review

```bash
repoman --pr-review
```

Scans changed files, diffs against the baseline, and prints a Markdown comment
containing only new or worsened findings.

### Baselines and suppressions

```bash
repoman --baseline-create      # accept current state
repoman --baseline-update      # fold in newly reviewed findings
repoman --baseline-prune       # drop entries no longer found

repoman --suppress <fingerprint> --reason "Legacy path, rewrite scheduled" \
  --owner "alice@example.com" --expiry 2026-09-01
repoman --unsuppress <fingerprint>
repoman --show-suppressed
```

Every suppression requires a reason and an owner, and can carry an expiry, so
the exception list stays reviewable. Inline suppression works too:

```python
# repoman-suppress: Legacy compatibility layer, remove in v2.0
def old_api_wrapper(...):
    ...
```

### Explain, export, diff

```bash
# Deep detail on one finding, by ID or by fingerprint
repoman --explain code_debt-0001
repoman --explain "$FINGERPRINT"   # copy one from the scan output or JSON report

# Issue-ready Markdown packets, all of them or one finding's
repoman --format github-issues
repoman --issue-target code_debt-0001

# What changed between two JSON reports
repoman --diff report_a.json report_b.json
```

IDs like `code_debt-0001` are stable only within one scan. Fingerprints are
stable across scans, so they are what you put in a baseline, a suppression, or a
ticket.

## Configuration

`config.yaml` in the project root. The file shipped in this repository documents
every key; the shape is:

```yaml
target:
  include_dirs: ["src", "lib"]
  exclude_dirs: ["node_modules", "__pycache__", ".venv"]

scanners:
  code_debt: { enabled: true }
  architecture_debt: { enabled: true }
  testing_debt: { enabled: true }
  documentation_debt: { enabled: true }
  infrastructure_debt: { enabled: true }
  agent_native_debt: { enabled: true }

thresholds:
  complexity: { max_per_function: 10, nesting_depth_max: 3 }
  size: { max_function_lines: 50, max_file_lines: 1000 }

gates:
  max_debt_score: 640
  max_critical_items: 3
  max_high_items: 10

impact:
  developer_hourly_rate: 150
```

`exclude_dirs` entries are path segments skipped anywhere in the tree, not globs.
`--exclude-dirs` merges more at the command line.

## GitHub Actions

```yaml
name: RepoMan

on: [push, pull_request]

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0   # churn analysis needs history
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -e ".[dev]"
      - run: repoman --ci
```

Pre-commit hook:

```yaml
repos:
  - repo: local
    hooks:
      - id: repoman
        name: RepoMan
        entry: repoman
        args: ["--precommit", "--precommit-scope", "staged"]
        language: system
        pass_filenames: false
```

## Honest boundaries

What this tool is not, and what you should discount:

- **The 1000-point score is a designed scale, not a measurement.** Weights and
  thresholds were chosen by me. A score of 477 means "this configuration of
  RepoMan, on this tree, today". Comparing scores across repositories is not
  supported; comparing one repository to its own history is.
- **Costs are estimates built on an hourly rate you configure.** They combine
  severity heuristics with git churn and any manual metrics you supply. Findings
  whose basis is severity heuristics alone are the weakest, and the console
  output tells you the split. The roadmap caps phase totals when the stacked sum
  is heuristic-heavy, because the raw sum over-counts. Treat the numbers as
  relative ranking, not as a budget line.
- **Confidence is reported, not assumed.** Every finding carries a tier of
  `strong`, `moderate`, or `heuristic`, and low-confidence findings are separated
  into an advisory section that does not affect the score.
- **Detection is static and pattern-based.** Duplication uses normalized-line
  hashing, complexity comes from radon and lizard, nesting depth uses
  indentation. There are false positives; the Python 2 `print` detector currently
  flags some modern code in this very repository.
- **Not published to PyPI.** The `repoman` name there belongs to an unrelated
  project. This repo installs as package `repoman-debt` with console script
  `repoman`. Install from a checkout (see [Install](#install)).
- **RepoMan does not pass its own gates.** The `gates:` block in `config.yaml`
  is aspirational, so CI runs the dogfood scan with `--fail-on-low-signal` (the
  scan must produce signal) rather than `--ci` (the repository must pass). I
  would rather ship a truthful red than a tuned green.

## Development

```bash
uv sync --extra dev   # or: pip install -e ".[dev]"

ruff check .        # lint
black --check .     # format
pytest              # tests
```

Ruff's enforced rule set is declared in `pyproject.toml` rather than inherited
from whatever version happens to install, so CI does not go red on an unrelated
commit.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) is the deep reference: pipeline,
finding model, fingerprint schema, baseline and suppression formats, and the
output contract for each mode. [CONTRIBUTING.md](CONTRIBUTING.md) covers the
changelog discipline for changes that move the numbers.
[docs/brand/BRAND.md](docs/brand/BRAND.md) documents the RepoMan mascot and
logo variants.

## License

MIT. See [LICENSE](LICENSE).
