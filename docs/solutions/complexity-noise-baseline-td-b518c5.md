# High cyclomatic-complexity pile-on (baseline / thresholds) — td-b518c5

When the same hot spot trips **both** `high-complexity` and `long-method` (or related size rules), fingerprints differ so both rows stay in the report — that is intentional per-file identity.

**Minimal noise controls (pick one):**

1. **YAML** — Raise `thresholds.complexity.warn_per_function` / `max_per_function` for your stack, or tighten `target.include_dirs` so generated/vendor trees never enter the corpus.
2. **Baseline** — Accept the noisier row in `.tds-baseline.json` after human review; suppress the other if duplicate action is identical.
3. **CI** — Use baseline diff mode so only **new** complexity debt blocks merges.

Avoid lowering global defaults in the scanner for all users unless a release explicitly targets calibration (see [CONTRIBUTING.md](../../CONTRIBUTING.md) for changelog rules).
