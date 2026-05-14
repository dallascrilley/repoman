# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] — 2026-05-13

### Added

- CLI `tech-debt-scan` / `tds` with configurable YAML (`config.yaml`) and Rich console output
- Scanners across code, architecture, testing, documentation, infrastructure, and agent-native debt
- Stable finding fingerprints, baselines (`.tds-baseline.json`), suppressions, and PR review mode
- Precommit mode with NDJSON output for hooks and agents
- JSON and Markdown reporters, debt history and forecast sections in reports
- GitHub Actions CI: lint (ruff), format (black 26.x), pytest, self-scan with `--ci --fail-on-critical`

### Changed

- Impact analysis: churn-backed cost estimates and shared cost-basis text in Markdown
- Core pipeline deduplicates findings by fingerprint before impact scoring
- Dev tooling: Black pinned to 26.x for local/CI parity

[1.0.0]: https://github.com/DallasCrilleyMarTech/tech-debt-scanner/releases/tag/v1.0.0
