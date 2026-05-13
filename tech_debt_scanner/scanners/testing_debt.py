"""Testing Debt Scanner — coverage gaps, test quality, missing tests."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import TYPE_CHECKING

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)
from tech_debt_scanner.scanners.base import BaseScanner
from tech_debt_scanner.utils.file_utils import LanguageDetector, read_file_lines
from tech_debt_scanner.utils.metrics import cap_effort_hours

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

    # Test directories
    TEST_DIRS = {"tests", "test", "spec", "__tests__", "testing", "t"}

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

        # Separate source and test files
        source_files: list[Path] = []
        test_files: set[str] = set()

        for fp in files:
            is_test = any(re.search(p, Path(fp).name) for p in self.TEST_FILE_PATTERNS)
            is_in_test_dir = any(d in fp.parts for d in self.TEST_DIRS)

            if is_test or is_in_test_dir:
                test_files.add(
                    Path(fp)
                    .stem.replace("test_", "")
                    .replace("_test", "")
                    .replace(".test", "")
                    .replace(".spec", "")
                )
            else:
                source_files.append(fp)

        # Find source files without tests
        untested: list[Path] = []
        for sf in source_files:
            stem = sf.stem
            # Check various naming conventions
            has_test = (
                f"test_{stem}" in test_files
                or f"{stem}_test" in test_files
                or stem in test_files
                or f"{stem}.test" in test_files
                or f"{stem}.spec" in test_files
            )
            if not has_test:
                untested.append(sf)

        if untested:
            untested_ratio = len(untested) / max(len(source_files), 1) * 100
            severity = (
                Severity.CRITICAL
                if untested_ratio > 50
                else Severity.HIGH if untested_ratio > 30 else Severity.MEDIUM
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
                )
            )

        return findings

    # ── Test Quality ───────────────────────────────────────────────────

    def _scan_test_quality(self, files: list[Path]) -> list[DebtFinding]:
        """Check test file quality."""
        findings: list[DebtFinding] = []

        # Find test files
        test_files = []
        for fp in files:
            is_test = any(re.search(p, Path(fp).name) for p in self.TEST_FILE_PATTERNS)
            is_in_test_dir = any(d in fp.parts for d in self.TEST_DIRS)
            if is_test or is_in_test_dir:
                test_files.append(fp)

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

        source_count = 0
        test_count = 0

        for fp in files:
            is_test = any(re.search(p, Path(fp).name) for p in self.TEST_FILE_PATTERNS)
            is_in_test_dir = any(d in fp.parts for d in self.TEST_DIRS)
            if is_test or is_in_test_dir:
                test_count += 1
            else:
                source_count += 1

        if source_count > 0:
            ratio = test_count / source_count
            if ratio < th.min_test_ratio:
                findings.append(
                    self._make_finding(
                        rule="low-test-ratio",
                        category=DebtCategory.TESTING,
                        subcategory=DebtSubcategory.MISSING_TESTS,
                        severity=Severity.MEDIUM,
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
                    )
                )

        return findings
