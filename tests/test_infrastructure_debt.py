"""Regression tests for CI workflow detection."""

from __future__ import annotations

from pathlib import Path

import pytest

from repoman.config import ScannerConfig
from repoman.scanners.infrastructure_debt import InfrastructureDebtScanner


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
""".strip() + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = InfrastructureDebtScanner(cfg).scan([])

    assert all(f.rule != "ci-no-tests" for f in findings)
    assert all(f.rule != "ci-no-lint" for f in findings)


def test_github_actions_recognizes_pnpm_and_bun_test_steps_with_flags(
    tmp_path: Path,
) -> None:
    """pnpm/bun test steps stay detected when CLI options precede the script."""
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(
        """
name: CI
on:
  push:
jobs:
  web:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: pnpm/action-setup@v4
      - run: pnpm install --frozen-lockfile
      - run: pnpm biome check .
      - run: pnpm --filter web test
      - run: pnpm -r test
      - run: bun run test
""".strip() + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = InfrastructureDebtScanner(cfg).scan([])

    assert all(f.rule != "ci-no-tests" for f in findings)
    assert all(f.rule != "ci-no-lint" for f in findings)


def test_build_only_pnpm_workflow_still_requires_tests(tmp_path: Path) -> None:
    """Install/build scripts stay distinguishable from test scripts."""
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "build.yml").write_text(
        """
name: Build
on:
  push:
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pnpm install --frozen-lockfile
      - run: pnpm -r build
""".strip() + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = InfrastructureDebtScanner(cfg).scan([])

    assert any(f.rule == "ci-no-tests" for f in findings)


@pytest.mark.parametrize(
    ("command", "runs_tests"),
    [
        ("pnpm --filter web test", True),
        ("pnpm --filter=web test", True),
        ('pnpm --filter "./packages/*" test', True),
        ("pnpm --filter test test", True),
        ("pnpm -w test", True),
        ("npm -w web test", True),
        ("yarn --cwd app test", True),
        ("bun --cwd app run test", True),
        ("pnpm --filter test build", False),
        ("pnpm -F test build", False),
        ("pnpm --filter=test build", False),
        ("npm --prefix test run build", False),
        ("yarn --cwd test build", False),
        ("bun --cwd test run build", False),
        ('pnpm --filter="web app" test', True),
        ("yarn --cwd='my app' test", True),
        ("npm --registry https://registry.npmjs.org test", True),
        ("npm --registry test run build", False),
        ("npm --force test", True),
        ("npm --legacy-peer-deps -f test", True),
        ("yarn --non-interactive test", True),
        ("pnpm --filter a --fail-if-no-match test", True),
        ("pnpm -r --no-bail --stream test", True),
    ],
)
def test_option_value_named_test_is_not_a_test_script(
    tmp_path: Path, command: str, runs_tests: bool
) -> None:
    """Only the script name decides, not the value of an option before it."""
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "ci.yml").write_text(
        f"""
name: CI
on:
  push:
jobs:
  web:
    runs-on: ubuntu-latest
    steps:
      - run: {command}
""".strip() + "\n",
        encoding="utf-8",
    )

    findings = InfrastructureDebtScanner(ScannerConfig(project_root=tmp_path)).scan([])

    assert any(f.rule == "ci-no-tests" for f in findings) is not runs_tests


@pytest.mark.parametrize("option", ['--filter "a"', "--filter a", "--a", "--a=b"])
def test_many_options_without_a_test_script_do_not_backtrack(
    tmp_path: Path, option: str
) -> None:
    """Workflow content is untrusted, so a failing match must stay fast."""
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    command = " ".join(["pnpm", *[option] * 200, "build"])
    (workflows / "ci.yml").write_text(f"run: {command}\n", encoding="utf-8")

    findings = InfrastructureDebtScanner(ScannerConfig(project_root=tmp_path)).scan([])

    assert any(f.rule == "ci-no-tests" for f in findings)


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
""".strip() + "\n",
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
""".strip() + "\n",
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
""".strip() + "\n",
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
""".strip() + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = InfrastructureDebtScanner(cfg).scan([])

    assert any(f.rule == "ci-no-tests" for f in findings)
