# Migrating existing repositories

Use this checklist when adopting Tech Debt Scanner in a **brownfield** codebase so scope, baselines, and CI gates land in a safe order. See also [CI semantics: low-signal vs `--ci`](solutions/ci-semantics-low-signal-vs-ci.md).

## 1. Install and pin

- Require **Python 3.10+**.
- Install the CLI in the same environment CI uses, e.g. `pip install -e ".[dev]"` from a clone, or pin a released version in `requirements.txt` / `pyproject.toml` when published.

## 2. Fix scan scope first

- Copy the root [`config.yaml`](../config.yaml) pattern or run:
  - `tech-debt-scan --init-config --project-root .`
  - Optional: `tech-debt-scan --write-init-config tds-scope-hint.yaml` to capture suggested `include_dirs` and commented exclude hints.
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

1. `tech-debt-scan --baseline-create` (review output).
2. Commit `.tds-baseline.json` after human review.
3. In CI, use `tech-debt-scan --baseline --ci` so only **new** findings fail gates.

Use `tech-debt-scan --baseline-update` / `--baseline-prune` as debt is fixed or fingerprints drift.

## 5. Wire CI

Example sequence: `pip install -e ".[dev]"` → `ruff` / `black` / `pytest` (if applicable) → `tech-debt-scan --baseline --ci` (or `--ci` without baseline).

- Add **`--fail-on-low-signal`** only after `include_dirs` is stable; otherwise narrow scans can fail before gates. See [CI semantics](solutions/ci-semantics-low-signal-vs-ci.md).

## 6. Suppressions policy

- Prefer fixing or baselining over suppressing.
- Use [`.tds-suppressions.json`](../AGENTS.md) (or inline `tds-suppress:` comments) with **owner**, **reason**, and optional **expiry** so exceptions stay accountable.

## Rollback

| Step | How to undo |
|------|-------------|
| CI integration | Remove or comment the `tech-debt-scan` step (no server-side state). |
| Baseline | Stop passing `--baseline`; delete or revert `.tds-baseline.json` from version control. |
| Gates / scope | Revert `config.yaml` (or the path passed to `--config`). |
| Suppressions | Delete entries or set review to reject new suppressions. |

Scanner data is **file-local** (reports, history, baseline, suppressions); there is no database to migrate away from.

## Documented dry run (this repository)

**Repo:** [tech-debt-scanner](https://github.com/DallasCrilleyMarTech/tech-debt-scanner) (dogfooding)  
**Revision:** `7a28112` (2026-05-15)  
**Commands (local / CI-aligned):**

```bash
pip install -e ".[dev]"   # or uv sync + uv run
ruff check .
black --check .
pytest -v
tech-debt-scan --ci
```

**Outcome:** CI uses root [`config.yaml`](../config.yaml) with `target.include_dirs: [tech_debt_scanner]` and **`gates.max_debt_score: 640`** so the self-scan on the packaged tree passes numeric gates; matrix **Python 3.10 / 3.11 / 3.12** green on workflow run associated with that revision.

This documents a real path—not a hypothetical “greenfield defaults only” setup.
