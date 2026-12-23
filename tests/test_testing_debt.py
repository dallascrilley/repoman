"""Regression tests for testing-debt heuristics."""

from __future__ import annotations

from pathlib import Path

import pytest

from repoman.config import ScannerConfig
from repoman.models import Severity
from repoman.scanners.testing_debt import (
    TestingDebtScanner as TestingDebtScannerImpl,
)

TestingDebtScannerImpl.__test__ = False


def test_setup_and_support_files_are_not_classified_as_test_cases(
    tmp_path: Path,
) -> None:
    """Setup/support modules are not executable test cases."""
    src = tmp_path / "src"
    (src / "test").mkdir(parents=True)
    (tmp_path / "tests" / "support").mkdir(parents=True)
    (tmp_path / "tests" / "factories").mkdir(parents=True)
    support_files = [
        src / "test" / "setupTests.ts",
        src / "test" / "setup-db.ts",
        tmp_path / "tests" / "support" / "db.ts",
        tmp_path / "tests" / "factories" / "user.ts",
    ]
    (src / "test" / "setupTests.ts").write_text(
        "import '@testing-library/jest-dom';\n"
        "beforeAll(() => { process.env.TZ = 'UTC'; });\n",
        encoding="utf-8",
    )
    (src / "test" / "setup-db.ts").write_text(
        "export const resetDb = () => {};\n", encoding="utf-8"
    )
    (tmp_path / "tests" / "support" / "db.ts").write_text(
        "export const makeDb = () => ({});\n", encoding="utf-8"
    )
    (tmp_path / "tests" / "factories" / "user.ts").write_text(
        "export const makeUser = () => ({ id: 1 });\n", encoding="utf-8"
    )
    real_test = src / "button.test.tsx"
    real_test.write_text(
        "import { test, expect } from 'vitest';\n"
        "test('works', () => { expect(true).toBe(true); });\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["src", "tests"])
    scanner = TestingDebtScannerImpl(cfg)
    files = [*support_files, real_test]

    for support_file in support_files:
        assert scanner._is_real_test_file(support_file) is False
    assert scanner._is_real_test_file(real_test) is True

    no_assertions = [f for f in scanner.scan(files) if f.rule == "no-assertions"]
    assert no_assertions == []


def test_support_directory_names_do_not_hide_real_tests(tmp_path: Path) -> None:
    """A real test stays a test whatever its directory or checkout is called."""
    root = tmp_path / "fixtures" / "support"
    cfg = ScannerConfig(project_root=root, include_dirs=["src", "tests"])
    scanner = TestingDebtScannerImpl(cfg)

    for real_test in (
        "src/support/ticket.test.ts",
        "src/mocks/server.spec.ts",
        "src/test/java/acme/support/TicketTest.java",
        "src/test/setup-db.test.ts",
        "tests/checkout.ts",
    ):
        assert scanner._is_real_test_file(root / real_test) is True, real_test

    for support_file in ("tests/support/db.ts", "src/test/msw/server.ts"):
        assert scanner._is_real_test_file(root / support_file) is False, support_file


@pytest.mark.parametrize("parent", sorted(TestingDebtScannerImpl.TEST_DIRS))
def test_test_named_checkout_parent_does_not_mark_sources_as_tests(
    tmp_path: Path, parent: str
) -> None:
    root = tmp_path / parent / "project"
    source = root / "src" / "dashboard.ts"
    source.parent.mkdir(parents=True)
    source.write_text("export const dashboard = 1;\n", encoding="utf-8")
    scanner = TestingDebtScannerImpl(ScannerConfig(project_root=root))

    assert scanner._is_test_related_file(source) is False
    assert scanner._is_real_test_file(source) is False
    assert {f.rule for f in scanner.scan([source])} >= {
        "missing-tests",
        "low-test-ratio",
    }


def test_setup_support_files_are_not_flagged_as_no_assertion_tests(
    tmp_path: Path,
) -> None:
    src = tmp_path / "src"
    src.mkdir()
    setup = src / "test" / "setup.ts"
    setup.parent.mkdir(parents=True)
    setup.write_text(
        "import '@testing-library/jest-dom';\nexport const setup = true;\n",
        encoding="utf-8",
    )
    component = src / "button.tsx"
    component.write_text(
        "export function Button() { return null; }\n", encoding="utf-8"
    )
    component_test = src / "button.test.tsx"
    component_test.write_text(
        "import { test, expect } from 'vitest';\n"
        "test('works', () => { expect(true).toBe(true); });\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["src"])
    files = [setup, component, component_test]

    findings = TestingDebtScannerImpl(cfg).scan(files)

    no_assertions = [f for f in findings if f.rule == "no-assertions"]
    assert no_assertions == []


def test_missing_tests_recognizes_colocated_component_and_route_tests(
    tmp_path: Path,
) -> None:
    app = tmp_path / "src" / "routes"
    app.mkdir(parents=True)
    route = app / "dashboard.tsx"
    route.write_text("export function Dashboard() { return null; }\n", encoding="utf-8")
    route_test = app / "dashboard.spec.tsx"
    route_test.write_text(
        "import { test, expect } from 'vitest';\n"
        "test('dashboard', () => { expect(1).toBe(1); });\n",
        encoding="utf-8",
    )
    component_dir = tmp_path / "src" / "components"
    component_dir.mkdir(parents=True)
    component = component_dir / "user-card.tsx"
    component.write_text(
        "export function UserCard() { return null; }\n",
        encoding="utf-8",
    )
    component_test = component_dir / "user-card.test.tsx"
    component_test.write_text(
        "import { test, expect } from 'vitest';\n"
        "test('card', () => { expect(true).toBe(true); });\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["src"])
    files = [route, route_test, component, component_test]

    findings = TestingDebtScannerImpl(cfg).scan(files)

    missing = [f for f in findings if f.rule == "missing-tests"]
    assert missing == []


def test_missing_tests_reports_only_truly_untested_sources(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    tested = src / "api-client.ts"
    tested.write_text("export const api = {};\n", encoding="utf-8")
    tested_spec = src / "api-client.spec.ts"
    tested_spec.write_text(
        "import { test, expect } from 'vitest';\n"
        "test('api', () => { expect(true).toBe(true); });\n",
        encoding="utf-8",
    )
    untested = src / "session-store.ts"
    untested.write_text("export const sessionStore = {};\n", encoding="utf-8")
    support = src / "test" / "setup.ts"
    support.parent.mkdir(parents=True)
    support.write_text("export {};\n", encoding="utf-8")
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["src"])
    files = [tested, tested_spec, untested, support]

    findings = TestingDebtScannerImpl(cfg).scan(files)

    missing = [f for f in findings if f.rule == "missing-tests"]
    assert len(missing) == 1
    assert missing[0].metrics["untested_count"] == 1
    assert missing[0].metrics["total_source_files"] == 2
    assert missing[0].metrics["untested_files"] == [str(untested)]


def test_missing_tests_does_not_share_index_tests_across_route_siblings(
    tmp_path: Path,
) -> None:
    users = tmp_path / "src" / "routes" / "users"
    admin = tmp_path / "src" / "routes" / "admin"
    users.mkdir(parents=True)
    admin.mkdir(parents=True)
    users_index = users / "index.tsx"
    users_index.write_text("export const Users = () => null;\n", encoding="utf-8")
    admin_index = admin / "index.tsx"
    admin_index.write_text("export const Admin = () => null;\n", encoding="utf-8")
    users_test = users / "index.test.tsx"
    users_test.write_text(
        "import { test, expect } from 'vitest';\n"
        "test('users', () => { expect(true).toBe(true); });\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["src"])
    files = [users_index, admin_index, users_test]

    findings = TestingDebtScannerImpl(cfg).scan(files)

    missing = [f for f in findings if f.rule == "missing-tests"]
    assert len(missing) == 1
    assert missing[0].metrics["untested_count"] == 1
    assert missing[0].metrics["untested_files"] == [str(admin_index)]


def test_missing_tests_still_match_centralized_tests_for_unique_route_names(
    tmp_path: Path,
) -> None:
    routes = tmp_path / "src" / "routes"
    tests_dir = tmp_path / "src" / "__tests__"
    routes.mkdir(parents=True)
    tests_dir.mkdir(parents=True)
    route = routes / "dashboard.tsx"
    route.write_text("export const Dashboard = () => null;\n", encoding="utf-8")
    centralized_test = tests_dir / "dashboard.test.tsx"
    centralized_test.write_text(
        "import { test, expect } from 'vitest';\n"
        "test('dashboard', () => { expect(true).toBe(true); });\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["src"])

    findings = TestingDebtScannerImpl(cfg).scan([route, centralized_test])

    assert all(f.rule != "missing-tests" for f in findings)


def test_workspace_like_repo_downgrades_missing_tests_to_advisory(
    tmp_path: Path,
) -> None:
    (tmp_path / "pnpm-workspace.yaml").write_text(
        "packages:\n  - apps/*\n", encoding="utf-8"
    )
    app_dir = tmp_path / "apps" / "web"
    pkg_dir = tmp_path / "packages" / "ui"
    app_dir.mkdir(parents=True)
    pkg_dir.mkdir(parents=True)
    app_file = app_dir / "page.tsx"
    app_file.write_text("export const Page = () => null;\n", encoding="utf-8")
    pkg_file = pkg_dir / "button.tsx"
    pkg_file.write_text("export const Button = () => null;\n", encoding="utf-8")
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["src"])
    files = [app_file, pkg_file]

    findings = TestingDebtScannerImpl(cfg).scan(files)

    missing = [f for f in findings if f.rule == "missing-tests"]
    assert len(missing) == 1
    assert missing[0].severity == Severity.MEDIUM
    assert missing[0].is_advisory is True
    assert "workspace-style repo" in missing[0].evidence[0].lower()


def test_workspace_like_repo_downgrades_low_test_ratio_to_advisory(
    tmp_path: Path,
) -> None:
    (tmp_path / "pnpm-workspace.yaml").write_text(
        "packages:\n  - apps/*\n", encoding="utf-8"
    )
    app_dir = tmp_path / "apps" / "web"
    pkg_dir = tmp_path / "packages" / "ui"
    app_dir.mkdir(parents=True)
    pkg_dir.mkdir(parents=True)
    app_file = app_dir / "page.tsx"
    app_file.write_text("export const Page = () => null;\n", encoding="utf-8")
    pkg_file = pkg_dir / "button.tsx"
    pkg_file.write_text("export const Button = () => null;\n", encoding="utf-8")
    test_file = app_dir / "page.test.tsx"
    test_file.write_text(
        "import { test, expect } from 'vitest';\n"
        "test('page', () => { expect(true).toBe(true); });\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["src"])
    files = [app_file, pkg_file, test_file]

    findings = TestingDebtScannerImpl(cfg).scan(files)

    ratio = [f for f in findings if f.rule == "low-test-ratio"]
    assert len(ratio) == 1
    assert ratio[0].severity == Severity.LOW
    assert ratio[0].is_advisory is True
    assert "workspace-style repo" in ratio[0].evidence[0].lower()
