# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- Brace-language nesting depth no longer pairs prose control words in JSX text or comments with object-literal braces on later lines. Before: a TSX component whose JSX text contained words like "if", "for", or "while" followed by a line with inline object braces (e.g. `<div style={{display: {grid: {...}}}}>`) was reported as `deep-nesting` with an inflated depth, even though the file contains no deep control flow. After: only a line that starts with `{` can open the block of a control statement on the previous line (Allman style), and an object literal or JSX expression closed on its own line no longer lowers the depth of the control block around it. Migration: expect one fewer `code/deep-nesting` finding on affected TSX/JSX files, and a higher depth where inline objects used to hide real nesting; refresh or drop the corresponding baseline entry.
- Test-debt heuristics no longer classify setup/support modules as test cases. Before: files such as `src/test/setupTests.ts`, `src/test/setup-db.ts`, or anything under `tests/support/`, `tests/factories/`, or `src/test/msw/` counted as test files and could drive `testing/no-assertions` findings (and inflated the test ratio) despite containing no test cases. After: setup/support directories, known support stems (`setup`, `setupTests`, `conftest`, …), and compound support stems (`setup-db`, `test-setup`) are excluded from test-case classification, and weak `Test.`/`Tests.` filename matches no longer override a support stem (e.g. `setupTests.ts`). A file whose own name marks it as a test (`ticket.test.ts`, `TicketTest.java`) still counts in any directory, and directories above the project root are ignored. Migration: expect fewer `testing/no-assertions` findings and a lower reported test count on affected repositories; refresh or drop the corresponding baseline entries.
- CI test-step detection no longer misses package-manager invocations that put CLI options before the script name. Before: a workflow running `pnpm --filter web test`, `pnpm -r test`, or `bun run test` was reported as `ci-no-tests` (a false "missing tests" finding) because only `pnpm test` / `pnpm run test` matched. After: `npm`, `pnpm`, `yarn`, and `bun` test invocations tolerate intervening options and their values; install and build scripts (`pnpm install --frozen-lockfile`, `pnpm -r build`, `pnpm --filter test build`) are still not counted as tests. Migration: expect one fewer `infrastructure/ci-no-tests` finding on affected repositories; refresh or drop the corresponding baseline entry.

## [1.2.0] — 2026-08-12

### Changed

- **Renamed the project to RepoMan.** Before: distribution `plumbline-cli`, import package `plumbline`, command `plumbline`. After: distribution `repoman-debt` (PyPI names `repoman` and `repoman-cli` belong to unrelated projects), import package `repoman`, command `repoman`. Migration: reinstall from the repository, then rename `.plumbline-baseline.json` to `.repoman-baseline.json`, `.plumbline-suppressions.json` to `.repoman-suppressions.json`, inline `plumbline-suppress:` comments to `repoman-suppress:`, and `output.output_dir: plumbline-reports` to `repoman-reports`. Load paths still honor the Plumbline filenames and `plumbline-suppress` inline markers so existing trees keep working until you rename them.
- Scanner class `PlumblineScanner` is now `RepoManScanner`.
- Repository URL is `https://github.com/dallascrilley/repoman` (the previous `plumbline` name redirects after rename).

## [1.1.0] — 2026-08-12

### Changed

- **Renamed the project to Plumbline.** Before: distribution `tech-debt-scanner`, import package `tech_debt_scanner`, commands `tech-debt-scan` / `tds`. After: distribution `plumbline-cli`, import package `plumbline`, single command `plumbline`. Migration: reinstall from the repository, then rename `.tds-baseline.json` to `.plumbline-baseline.json`, `.tds-suppressions.json` to `.plumbline-suppressions.json`, inline `tds-suppress:` comments to `plumbline-suppress:`, and `output.output_dir: tech_debt_reports` to `plumbline-reports`.
- Ruff's enforced rule set is now declared in `pyproject.toml` (`select = ["E4", "E7", "E9", "F"]`) and the dev pin is `ruff>=0.16,<0.17`. Before: implicit defaults from an unpinned Ruff, which widened between releases and turned CI red on unrelated commits.
- CI's dogfood step is `plumbline --fail-on-low-signal` instead of `plumbline --ci`. Before: CI asserted the repository passed its own `gates:` block, which it does not. After: CI asserts the scan completes and produces signal.

### Added

- `confidence_tier` on findings (`strong` / `moderate` / `heuristic`) — included in JSON summary, NDJSON, roadmap rows, PR review detail, Markdown, console, `--explain`; see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for mapping vs numeric `confidence` and `confidence_label`.
- [docs/migration-existing-repos.md](docs/migration-existing-repos.md) — brownfield checklist (scope, baselines, gates, CI, rollback) and a dry-run record.
- `LICENSE` (MIT), `SECURITY.md`, and `docs/ARCHITECTURE.md`.

### Fixed

- Private tracker identifiers no longer leak into user-facing output. The micro-repo cap scan note read `Micro-repo scale cap (td-191b4a): …`; it now reads `Micro-repo scale cap: …`.
- `ruff check .` passes: removed a duplicated `PolishedText` import in `tests/test_polishers.py` and an f-string with no placeholders in `plumbline/reporters/html.py`.
- Docs and CI workflow: `--fail-on-critical` is not applied when `--ci` is used; document exit order, gates, and CI policy profiles in `README.md` / [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- README now documents the severity grade floor (critical findings cap the grade at C, five or more at D, ten or more high-severity at B), which previously contradicted the score-only grade scale on repos with few findings but one critical.
- `--version` is derived from `plumbline.__version__` instead of a second hardcoded string.
- README's `config.yaml` excerpt matches the shipped gates (`max_debt_score: 640`), and the `--explain` example uses a placeholder instead of a fingerprint that no longer exists.

## [1.0.0] — 2026-05-13

### Added

- CLI `tech-debt-scan` / `tds` with configurable YAML (`config.yaml`) and Rich console output
- Scanners across code, architecture, testing, documentation, infrastructure, and agent-native debt
- Stable finding fingerprints, baselines (`.tds-baseline.json`), suppressions, and PR review mode
- Precommit mode with NDJSON output for hooks and agents
- JSON and Markdown reporters, debt history and forecast sections in reports
- GitHub Actions CI: lint (ruff), format (black 26.x), pytest, self-scan with `--ci`

### Changed

- Impact analysis: churn-backed cost estimates and shared cost-basis text in Markdown
- Core pipeline deduplicates findings by fingerprint before impact scoring
- Dev tooling: Black pinned to 26.x for local/CI parity

[1.2.0]: https://github.com/dallascrilley/repoman/releases/tag/v1.2.0
[1.1.0]: https://github.com/dallascrilley/repoman/releases/tag/v1.1.0
[1.0.0]: https://github.com/dallascrilley/repoman/releases/tag/v1.0.0
