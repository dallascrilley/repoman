"""Testing Debt Scanner — coverage gaps, test quality, missing tests."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import TYPE_CHECKING

from repoman.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)
from repoman.scanners.base import BaseScanner
from repoman.utils.file_utils import LanguageDetector, read_file_lines
from repoman.utils.metrics import cap_effort_hours

if TYPE_CHECKING:
    pass


class TestingDebtScanner(BaseScanner):
    """Scans for testing-related debt: coverage gaps, test quality, missing tests."""

    name = "testing_debt"
    category = "testing"

    # Patterns for identifying test files
    TEST_FILE_PATTERNS = [
        r"^test_",
        r"_test\.",
        r"^test\.",
        r"\.test\.",
        r"\.spec\.",
        r"^spec_",
        r"Test\.",
        r"Tests\.",
        r"__tests__",
    ]
    # Patterns that identify a test case on their own. `Test.`/`Tests.` also
    # match inside support filenames such as `setupTests.ts`, so they are
    # "weak": they only classify a file as a test when the stem is not a
    # setup/support module.
    STRONG_TEST_FILE_PATTERNS = [
        r"^test_",
        r"_test\.",
        r"^test\.",
        r"\.test\.",
        r"\.spec\.",
        r"^spec_",
    ]

    # Test directories
    TEST_DIRS = {"tests", "test", "spec", "__tests__", "testing", "t"}
    TEST_SUPPORT_NAMES = {
        "setup",
        "setupTests",
        "setup-tests",
        "conftest",
        "fixtures",
        "fixture",
        "helpers",
        "helper",
        "utils",
        "mocks",
        "mock",
    }
    # Directory names that hold shared fixtures, factories, and mocks rather
    # than executable test cases. Files under them are test *support*, not
    # tests, so they must not drive assertions-missing or test-ratio findings.
    TEST_SUPPORT_DIRS = {
        "support",
        "fixtures",
        "fixture",
        "factories",
        "mocks",
        "msw",
    }
    WORKSPACE_ROOTS = {"apps", "packages", "services", "libs", "modules"}
    WORKSPACE_MARKERS = {"pnpm-workspace.yaml", "turbo.json", "nx.json", "lerna.json"}

    def scan(self, files: list[Path]) -> list[DebtFinding]:
        findings: list[DebtFinding] = []

        # 1. Test coverage analysis
        findings.extend(self._scan_coverage())

        # 2. Source files with no corresponding tests
        findings.extend(self._scan_missing_tests(files))

        # 3. Test quality checks
        findings.extend(self._scan_test_quality(files))

        # 4. Test-to-source ratio
        findings.extend(self._scan_test_ratio(files))

        return findings

    # ── Coverage Analysis ─────────────────────────────────────────────

    def _scan_coverage(self) -> list[DebtFinding]:
        """Parse coverage reports if available."""
        findings: list[DebtFinding] = []
        root = self.config.project_root

        # Check for coverage.xml (Python pytest-cov, PHP, etc.)
        coverage_xml = root / "coverage.xml"
        if coverage_xml.exists():
            findings.extend(self._parse_coverage_xml(coverage_xml))

        # Check for lcov.info
        lcov = root / "coverage" / "lcov.info"
        if lcov.exists():
            findings.extend(self._parse_lcov(lcov))

        # Check for .coverage (Python coverage.py)
        coverage_db = root / ".coverage"
        if coverage_db.exists() and not (root / "coverage.xml").exists():
            findings.append(
                self._make_finding(
                    rule="coverage-no-export",
                    category=DebtCategory.TESTING,
                    subcategory=DebtSubcategory.COVERAGE_GAPS,
                    severity=Severity.LOW,
                    title="Coverage data exists but no coverage.xml export",
                    description=(
                        "A .coverage database is present but no coverage.xml report. "
                        "Generate coverage.xml with `coverage xml` for CI integration."
                    ),
                    file_path=str(coverage_db),
                    metrics={},
                    remediation="Run `coverage xml` to generate a parseable coverage report.",
                    effort_hours=0.2,
                )
            )

        return findings

    def _parse_coverage_xml(self, xml_path: Path) -> list[DebtFinding]:
        """Parse a coverage.xml file and flag low-coverage files."""
        findings: list[DebtFinding] = []
        th = self.config.thresholds.testing

        try:
            tree = ET.parse(xml_path)
            root_el = tree.getroot()

            # Overall coverage
            line_rate = float(root_el.attrib.get("line-rate", "0"))
            coverage_pct = round(line_rate * 100, 1)

            if coverage_pct < th.min_coverage_pct:
                findings.append(
                    self._make_finding(
                        rule="low-coverage",
                        category=DebtCategory.TESTING,
                        subcategory=DebtSubcategory.COVERAGE_GAPS,
                        severity=(
                            Severity.CRITICAL
                            if coverage_pct < 30
                            else Severity.HIGH if coverage_pct < 60 else Severity.MEDIUM
                        ),
                        title=f"Low test coverage: {coverage_pct}% (target: {th.min_coverage_pct}%)",
                        description=(
                            f"Overall line coverage is {coverage_pct}%, below the "
                            f"target of {th.min_coverage_pct}%. Low coverage increases "
                            f"the risk of undetected bugs and makes refactoring dangerous."
                        ),
                        file_path=str(xml_path),
                        metrics={
                            "coverage_pct": coverage_pct,
                            "target": th.min_coverage_pct,
                            "gap": round(th.min_coverage_pct - coverage_pct, 1),
                        },
                        remediation=(
                            "Prioritize adding tests for the most-changed and most-critical "
                            "modules. Aim to increase coverage by 10% per sprint."
                        ),
                        effort_hours=cap_effort_hours(
                            (th.min_coverage_pct - coverage_pct) * 0.5
                        ),
                    )
                )

            # Find files with critically low coverage
            low_coverage_files = []
            for pkg in root_el.findall(".//package"):
                for cls in pkg.findall(".//class"):
                    filename = cls.attrib.get("filename", "unknown")
                    lr = float(cls.attrib.get("line-rate", "1"))
                    file_cov = round(lr * 100, 1)
                    lines_valid = cls.attrib.get("lines-valid", "0")

                    if file_cov < 20 and int(lines_valid) > 20:
                        low_coverage_files.append((filename, file_cov))

            if low_coverage_files:
                findings.append(
                    self._make_finding(
                        rule="critical-coverage-gaps",
                        category=DebtCategory.TESTING,
                        subcategory=DebtSubcategory.COVERAGE_GAPS,
                        severity=Severity.HIGH,
                        title=f"Files with critical coverage gaps: {len(low_coverage_files)} files",
                        description=(
                            f"{len(low_coverage_files)} files have <20% line coverage "
                            f"and >20 lines of code. These are high-risk areas with "
                            f"no effective test protection."
                        ),
                        metrics={
                            "low_coverage_count": len(low_coverage_files),
                            "files": low_coverage_files[:15],
                        },
                        remediation=(
                            "Add tests for these files starting with the most critical "
                            "business logic paths."
                        ),
                        effort_hours=cap_effort_hours(len(low_coverage_files) * 2.0),
                    )
                )

        except ET.ParseError:
            pass
        except Exception:
            pass

        return findings

    def _parse_lcov(self, lcov_path: Path) -> list[DebtFinding]:
        """Parse lcov.info and flag low-coverage files."""
        findings: list[DebtFinding] = []
        th = self.config.thresholds.testing

        try:
            text = lcov_path.read_text()
            files_data = {}
            current_file = None

            for line in text.splitlines():
                if line.startswith("SF:"):
                    current_file = line[3:]
                    files_data[current_file] = {"lf": 0, "lh": 0}
                elif line.startswith("LF:") and current_file:
                    files_data[current_file]["lf"] = int(line[3:])
                elif line.startswith("LH:") and current_file:
                    files_data[current_file]["lh"] = int(line[3:])

            total_lf = sum(d["lf"] for d in files_data.values())
            total_lh = sum(d["lh"] for d in files_data.values())
            coverage_pct = round(total_lh / max(total_lf, 1) * 100, 1)

            if coverage_pct < th.min_coverage_pct:
                findings.append(
                    self._make_finding(
                        rule="low-coverage",
                        category=DebtCategory.TESTING,
                        subcategory=DebtSubcategory.COVERAGE_GAPS,
                        severity=Severity.MEDIUM,
                        title=f"Low test coverage: {coverage_pct}% (target: {th.min_coverage_pct}%)",
                        description=f"Overall coverage from lcov is {coverage_pct}%.",
                        file_path=str(lcov_path),
                        metrics={
                            "coverage_pct": coverage_pct,
                            "target": th.min_coverage_pct,
                        },
                        remediation="Increase test coverage to meet the target threshold.",
                        effort_hours=cap_effort_hours(
                            (th.min_coverage_pct - coverage_pct) * 0.5
                        ),
                    )
                )

        except Exception:
            pass

        return findings

    # ── Missing Tests ──────────────────────────────────────────────────

    def _scan_missing_tests(self, files: list[Path]) -> list[DebtFinding]:
        """Find source files with no corresponding test file."""
        findings: list[DebtFinding] = []

        source_files = [fp for fp in files if not self._is_test_related_file(fp)]
        test_files = [fp for fp in files if self._is_real_test_file(fp)]
        test_targets = {
            candidate for tf in test_files for candidate in self._test_candidates(tf)
        }
        stem_counts: dict[str, int] = {}
        for source_file in source_files:
            stem = source_file.stem.lower()
            stem_counts[stem] = stem_counts.get(stem, 0) + 1

        # Find source files without tests
        untested: list[Path] = []
        for sf in source_files:
            has_test = bool(
                self._source_candidates(
                    sf,
                    allow_generic_fallback=stem_counts.get(sf.stem.lower(), 0) == 1,
                )
                & test_targets
            )
            if not has_test:
                untested.append(sf)

        if untested:
            untested_ratio = len(untested) / max(len(source_files), 1) * 100
            workspace_like = self._is_workspace_like_repo(files)
            severity = (
                Severity.CRITICAL
                if untested_ratio > 50
                else Severity.HIGH if untested_ratio > 30 else Severity.MEDIUM
            )
            confidence = 0.95
            evidence = []
            if workspace_like:
                severity = Severity.MEDIUM
                confidence = 0.55
                evidence.append(
                    "Workspace-style repo detected; exact source-to-test pairing is heuristic and downgraded to advisory review."
                )
            findings.append(
                self._make_finding(
                    rule="missing-tests",
                    category=DebtCategory.TESTING,
                    subcategory=DebtSubcategory.MISSING_TESTS,
                    severity=severity,
                    title=f"Untested source files: {len(untested)}/{len(source_files)} ({round(untested_ratio)}%)",
                    description=(
                        f"{len(untested)} out of {len(source_files)} source files "
                        f"have no corresponding test file. This represents a significant "
                        f"testing gap."
                    ),
                    metrics={
                        "untested_count": len(untested),
                        "total_source_files": len(source_files),
                        "untested_ratio": round(untested_ratio, 1),
                        "untested_files": [str(f) for f in untested[:20]],
                    },
                    remediation=(
                        "Start by writing tests for the most frequently changed "
                        "or most critical untested files. Prioritize files with "
                        "business logic over simple data definitions."
                    ),
                    effort_hours=cap_effort_hours(len(untested) * 1.5),
                    confidence=confidence,
                    evidence=evidence,
                )
            )

        return findings

    # ── Test Quality ───────────────────────────────────────────────────

    def _scan_test_quality(self, files: list[Path]) -> list[DebtFinding]:
        """Check test file quality."""
        findings: list[DebtFinding] = []

        # Find test files
        test_files = [fp for fp in files if self._is_real_test_file(fp)]

        if not test_files:
            return findings

        # Check for assertions in test files
        empty_tests = []
        no_assert_tests = []

        for tf in test_files:
            text = "".join(read_file_lines(tf))
            lang = LanguageDetector.detect(tf)

            # Find test functions
            test_funcs = re.findall(
                r"(?:def test_\w+|it\(|test\(|Test\s+\w+)", text, re.IGNORECASE
            )

            # Check for absence of assertions
            assertion_patterns = {
                "python": r"assert|self\.assert|\.assert_",
                "javascript": r"expect\(|assert\.|\.toBe\(|\.toEqual\(|should\(",
                "typescript": r"expect\(|assert\.|\.toBe\(|\.toEqual\(|should\(",
                "java": r"assert|assertEquals|assertThat|verify\(",
                "go": r"\.Error|\.Fatal|\.Fail",
                "rust": r"assert!|assert_eq!|\.unwrap",
            }

            assert_pattern = assertion_patterns.get(lang, r"assert")
            has_assertions = bool(re.search(assert_pattern, text, re.IGNORECASE))

            if not has_assertions:
                no_assert_tests.append(str(tf))

            if len(test_funcs) == 0:
                empty_tests.append(str(tf))

        if no_assert_tests:
            findings.append(
                self._make_finding(
                    rule="no-assertions",
                    category=DebtCategory.TESTING,
                    subcategory=DebtSubcategory.TEST_QUALITY,
                    severity=Severity.HIGH,
                    title=f"Test files without assertions: {len(no_assert_tests)}",
                    description=(
                        f"{len(no_assert_tests)} test files contain no assertions. "
                        f"Tests that don't assert anything provide false confidence."
                    ),
                    metrics={
                        "no_assertion_count": len(no_assert_tests),
                        "files": no_assert_tests[:10],
                    },
                    remediation=(
                        "Add meaningful assertions to these test files. Every test "
                        "should verify at least one expected behavior."
                    ),
                    effort_hours=cap_effort_hours(len(no_assert_tests) * 0.5),
                )
            )

        return findings

    # ── Test Ratio ─────────────────────────────────────────────────────

    def _scan_test_ratio(self, files: list[Path]) -> list[DebtFinding]:
        """Check the ratio of test files to source files."""
        findings: list[DebtFinding] = []
        th = self.config.thresholds.testing

        test_count = sum(1 for fp in files if self._is_real_test_file(fp))
        source_count = sum(1 for fp in files if not self._is_test_related_file(fp))

        if source_count > 0:
            ratio = test_count / source_count
            if ratio < th.min_test_ratio:
                workspace_like = self._is_workspace_like_repo(files)
                confidence = 0.95
                severity = Severity.MEDIUM
                evidence = []
                if workspace_like:
                    confidence = 0.55
                    severity = Severity.LOW
                    evidence.append(
                        "Workspace-style repo detected; repo-level test ratio is a weak heuristic and downgraded to advisory review."
                    )
                findings.append(
                    self._make_finding(
                        rule="low-test-ratio",
                        category=DebtCategory.TESTING,
                        subcategory=DebtSubcategory.MISSING_TESTS,
                        severity=severity,
                        title=f"Low test-to-source ratio: {round(ratio, 2)} ({test_count}/{source_count})",
                        description=(
                            f"Found {test_count} test files for {source_count} source files "
                            f"(ratio: {round(ratio, 2)}). Target is {th.min_test_ratio}."
                        ),
                        metrics={
                            "test_files": test_count,
                            "source_files": source_count,
                            "ratio": round(ratio, 2),
                            "target": th.min_test_ratio,
                        },
                        remediation=(
                            "Increase test coverage by writing tests for untested modules. "
                            "Aim for at least 1 test file per source module."
                        ),
                        effort_hours=cap_effort_hours(
                            (source_count - test_count) * 1.0
                        ),
                        confidence=confidence,
                        evidence=evidence,
                    )
                )

        return findings

    def _is_test_related_file(self, path: Path) -> bool:
        """Return True for test-case files and test support files."""
        file_name = path.name
        return any(
            re.search(pattern, file_name) for pattern in self.TEST_FILE_PATTERNS
        ) or any(part in self.TEST_DIRS for part in path.parts)

    def _is_real_test_file(self, path: Path) -> bool:
        """Return True only for files that likely contain executable test cases."""
        if not self._is_test_related_file(path):
            return False

        stem_lower = path.stem.lower()
        lowered_names = {part.lower() for part in path.parts}

        # Test-support directories hold fixtures, factories, and mocks — files
        # under them are not executable test cases even when a filename pattern
        # would otherwise match (e.g. tests/factories/user.test-data.ts).
        if lowered_names & self.TEST_SUPPORT_DIRS:
            return False

        if any(
            re.search(pattern, path.name) for pattern in self.STRONG_TEST_FILE_PATTERNS
        ):
            return True

        if stem_lower in {name.lower() for name in self.TEST_SUPPORT_NAMES}:
            return False

        # Compound support stems such as `setup-db`, `setup-db.matchers`, or
        # `test-setup` carry a setup/support token, which a plain source module
        # never does; strong filename patterns were already checked above.
        stem_tokens = re.split(r"[^a-z0-9]+", stem_lower)
        if {"setup", "support", "helper", "helpers", "fixture", "mock"} & set(
            stem_tokens
        ):
            return False

        if any(re.search(pattern, path.name) for pattern in self.TEST_FILE_PATTERNS):
            return True

        return not any(part.lower() in self.TEST_SUPPORT_NAMES for part in path.parts)

    @staticmethod
    def _normalize_test_stem(stem: str) -> str:
        """Strip common test affixes from a file stem."""
        normalized = stem
        for prefix in ("test_", "spec_"):
            if normalized.startswith(prefix):
                normalized = normalized[len(prefix) :]
        for suffix in ("_test", "_spec", ".test", ".spec", "-test", "-spec"):
            if normalized.endswith(suffix):
                normalized = normalized[: -len(suffix)]
        return normalized

    def _test_candidates(self, path: Path) -> set[str]:
        """Return normalized match keys for a real test file."""
        stem = self._normalize_test_stem(path.stem)
        scoped_candidates = self._scoped_candidates(path, stem.lower())
        candidates = scoped_candidates or {stem.lower()}

        return candidates

    def _source_candidates(
        self, path: Path, *, allow_generic_fallback: bool = True
    ) -> set[str]:
        """Return normalized match keys for a source file."""
        stem = path.stem.lower()
        scoped_candidates = self._scoped_candidates(path, stem)
        candidates = set(scoped_candidates)
        if allow_generic_fallback or not scoped_candidates:
            candidates.add(stem)

        return candidates

    @staticmethod
    def _scoped_candidates(path: Path, stem: str) -> set[str]:
        """Return path-aware candidate keys for colocated route/component tests."""
        lowered_parts = [part.lower() for part in path.parts]
        candidates: set[str] = set()

        for anchor in ("routes", "components"):
            if anchor not in lowered_parts:
                continue
            anchor_idx = lowered_parts.index(anchor)
            scoped_parts = lowered_parts[anchor_idx:-1] + [stem]
            candidates.add("/".join(scoped_parts))

        return candidates

    def _is_workspace_like_repo(self, files: list[Path]) -> bool:
        """Return True when repo structure makes exact file-pair test matching weak."""
        root = self.config.project_root
        if any((root / marker).exists() for marker in self.WORKSPACE_MARKERS):
            return True

        top_level_roots = {
            path.parts[0].lower()
            for path in (
                file_path.relative_to(root)
                for file_path in files
                if file_path.is_absolute() and root in file_path.parents
            )
            if path.parts
        }
        return len(top_level_roots & self.WORKSPACE_ROOTS) >= 2
