# CI semantics: `--ci` vs `--fail-on-low-signal`

**Product rule**

- **`--ci`** — After the scan completes and reports are emitted, the CLI evaluates **only** the YAML `gates:` block (debt score floor, max critical/high counts). It does **not** treat `scan_quality == low` as a failure unless you add the second flag below.
- **`--fail-on-low-signal`** — After reporting, if `scan_quality` is `low` (e.g. zero files scanned, or coverage below `scan_quality.coverage_low_pct` when enough candidate files exist), the process exits with code **1**. This check runs **before** the `--ci` gate branch, so you can fail fast on bad scope without running gate math.
- **Together** — `--ci --fail-on-low-signal` enforces both: low-signal exits first; if quality is medium/high, YAML gates still apply.

**Evidence** — implementation order in `plumbline/cli.py` (`fail_on_low_signal` then `args.ci` gates).

**Docs map** — README “CI Mode”; [docs/ARCHITECTURE.md](../ARCHITECTURE.md) CI section; `plumbline --help` for ` --ci` / `--fail-on-low-signal`.
