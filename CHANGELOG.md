# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `confidence_tier` on findings (`strong` / `moderate` / `heuristic`) — included in JSON summary, NDJSON, roadmap rows, PR review detail, Markdown, console, `--explain`; see `AGENTS.md` for mapping vs numeric `confidence` and `confidence_label`.
- [docs/migration-existing-repos.md](docs/migration-existing-repos.md) — brownfield checklist (scope, baselines, gates, CI, rollback) and a dry-run record.

### Fixed

- Docs and CI workflow: `--fail-on-critical` is not applied when `--ci` is used; document exit order, gates, and CI policy profiles in `README.md` / `AGENTS.md`.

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

[1.0.0]: https://github.com/DallasCrilleyMarTech/tech-debt-scanner/releases/tag/v1.0.0
