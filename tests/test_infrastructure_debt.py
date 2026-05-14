"""Regression tests for CI workflow detection."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.scanners.infrastructure_debt import InfrastructureDebtScanner


def test_github_actions_recognizes_modern_js_test_and_lint_steps(
    tmp_path: Path,
) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(
        """
name: CI
on:
  pull_request:
  push:
jobs:
  web:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: pnpm/action-setup@v4
      - run: pnpm install --frozen-lockfile
      - run: pnpm biome check .
      - run: pnpm test -- --coverage
      - run: pnpm exec vitest run apps/etl
      - run: pnpm exec playwright test
""".strip()
        + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = InfrastructureDebtScanner(cfg).scan([])

    assert all(f.rule != "ci-no-tests" for f in findings)
    assert all(f.rule != "ci-no-lint" for f in findings)


def test_scheduled_probe_workflow_is_not_flagged_for_missing_tests(
    tmp_path: Path,
) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "uptime-probe.yml").write_text(
        """
name: Uptime Probe
on:
  schedule:
    - cron: '*/5 * * * *'
jobs:
  probe:
    runs-on: ubuntu-latest
    steps:
      - run: curl -fsSL https://example.com/health
""".strip()
        + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = InfrastructureDebtScanner(cfg).scan([])

    assert all(f.rule != "ci-no-tests" for f in findings)
    assert all(f.rule != "ci-no-lint" for f in findings)


def test_scheduled_workflow_with_probe_like_name_still_requires_tests(
    tmp_path: Path,
) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "nightly-health-release.yml").write_text(
        """
name: Nightly Health Release
on:
  schedule:
    - cron: '0 2 * * *'
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pnpm install --frozen-lockfile
      - run: pnpm build
""".strip()
        + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = InfrastructureDebtScanner(cfg).scan([])

    assert any(f.rule == "ci-no-tests" for f in findings)


def test_deploy_workflow_is_not_flagged_for_missing_tests_or_lint(
    tmp_path: Path,
) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "deploy-dokploy.yml").write_text(
        """
name: Deploy Dokploy
on:
  workflow_dispatch:
jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: dokploy deploy production
""".strip()
        + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = InfrastructureDebtScanner(cfg).scan([])

    assert all(f.rule != "ci-no-tests" for f in findings)
    assert all(f.rule != "ci-no-lint" for f in findings)


def test_build_status_workflow_with_status_probe_still_requires_tests(
    tmp_path: Path,
) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "build-status.yml").write_text(
        """
name: Build Status
on:
  push:
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: curl -I https://example.com/status
      - run: pnpm build
""".strip()
        + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = InfrastructureDebtScanner(cfg).scan([])

    assert any(f.rule == "ci-no-tests" for f in findings)
