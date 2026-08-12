# Migrating existing repositories

Use this checklist when adopting Plumbline in a **brownfield** codebase so scope, baselines, and CI gates land in a safe order. See also [CI semantics: low-signal vs `--ci`](solutions/ci-semantics-low-signal-vs-ci.md).

## 1. Install and pin

- Require **Python 3.10+**.
- Install the CLI in the same environment CI uses, e.g. `pip install -e ".[dev]"` from a clone, or pin a released version in `requirements.txt` / `pyproject.toml` when published.

## 2. Fix scan scope first

- Copy the root [`config.yaml`](../config.yaml) pattern or run:
  - `plumbline --init-config --project-root .`
  - Optional: `plumbline --write-init-config plumbline-scope-hint.yaml` to capture suggested `include_dirs` and commented exclude hints.
- Edit **`target.include_dirs`** so real source roots are explicit (flat Python packages, `cmd`/`internal`, `apps`/`packages`, etc.). Relying only on inference can yield **medium/low `scan_quality`** until roots match the tree.
- Add **`target.exclude_dirs`** for agent hubs, caches, or vendored trees if they inflate the candidate denominator.

## 3. Dry-run locally

- Run a full scan (not `--precommit`) and inspect JSON or Markdown reports:
  - `scan_quality`, `scan_quality_reasons`, `source_coverage_pct`
  - `scan_notes` for monorepo guardrails or fallback behavior
- Confirm `files_scanned` and findings look plausible for your repo size.

## 4. Choose enforcement strategy

**Option A — Gate tuning:** Relax `gates.max_debt_score`, `max_critical_items`, and `max_high_items` until the score reflects your agreed baseline, then tighten over time.

**Option B — Baseline (recommended for large legacy debt):**

1. `plumbline --baseline-create` (review output).
2. Commit `.plumbline-baseline.json` after human review.
3. In CI, use `plumbline --baseline --ci` so only **new** findings fail gates.

Use `plumbline --baseline-update` / `--baseline-prune` as debt is fixed or fingerprints drift.

## 5. Wire CI

Example sequence: `pip install -e ".[dev]"` → `ruff` / `black` / `pytest` (if applicable) → `plumbline --baseline --ci` (or `--ci` without baseline).

- Add **`--fail-on-low-signal`** only after `include_dirs` is stable; otherwise narrow scans can fail before gates. See [CI semantics](solutions/ci-semantics-low-signal-vs-ci.md).

## 6. Suppressions policy

- Prefer fixing or baselining over suppressing.
- Use [`.plumbline-suppressions.json`](ARCHITECTURE.md) (or inline `plumbline-suppress:` comments) with **owner**, **reason**, and optional **expiry** so exceptions stay accountable.

## Rollback

| Step | How to undo |
|------|-------------|
| CI integration | Remove or comment the `plumbline` step (no server-side state). |
| Baseline | Stop passing `--baseline`; delete or revert `.plumbline-baseline.json` from version control. |
| Gates / scope | Revert `config.yaml` (or the path passed to `--config`). |
| Suppressions | Delete entries or set review to reject new suppressions. |

Scanner data is **file-local** (reports, history, baseline, suppressions); there is no database to migrate away from.

## Documented dry run (this repository)

**Repo:** [plumbline](https://github.com/dallascrilley/plumbline) (dogfooding)  
**Commands (local / CI-aligned):**

```bash
pip install -e ".[dev]"   # or uv sync + uv run
ruff check .
black --check .
pytest -v
plumbline --fail-on-low-signal
```

**Outcome (2026-08-11):** CI uses root [`config.yaml`](../config.yaml) with
`target.include_dirs: [plumbline]`, which gives a HIGH-quality scan at 100%
coverage of the packaged tree on Python 3.10 / 3.11 / 3.12. The self-scan does
**not** pass the `gates:` block in that file: it scores 477/1000 against a
`max_debt_score` floor of 640, with 12 critical and 40 high findings. So CI runs
`--fail-on-low-signal` (the scan must produce signal) rather than `--ci` (the
repository must pass its own gates).

That is the honest brownfield shape, and it is the point of this checklist: a
real repository adopting Plumbline will also fail its aspirational gates on day
one. Record the state with `--baseline-create`, gate on the diff, and move the
floor as debt comes down.
