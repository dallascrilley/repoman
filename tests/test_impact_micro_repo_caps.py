"""Micro-repository severity ceilings (td-191b4a)."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.analyzers.impact import ImpactAnalyzer
from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    ScanResult,
    Severity,
)
from tech_debt_scanner.utils.file_utils import build_scan_scope_banner

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_micro_repo_cap_downgrades_capped_rules() -> None:
    cfg = ScannerConfig(project_root=REPO_ROOT)
    cfg.impact.micro_repo_severity_caps.enabled = True
    cfg.impact.micro_repo_severity_caps.max_files_inclusive = 100
    cfg.impact.micro_repo_severity_caps.capped_rules = ("missing-tests",)

    scan = ScanResult(project_name="p")
    scan.total_files_scanned = 3
    scan.total_lines_scanned = 900
    scan.findings = [
        DebtFinding(
            id="m1",
            category=DebtCategory.TESTING,
            subcategory=DebtSubcategory.MISSING_TESTS,
            severity=Severity.HIGH,
            title="coverage",
            description="",
            rule="missing-tests",
            fingerprint="fp",
            file_path="src/a.py",
        )
    ]

    ImpactAnalyzer(cfg).analyze(scan)

    assert scan.findings[0].severity == Severity.MEDIUM
    assert scan.micro_repo_cap_findings_adjusted == 1
    assert any("micro-repo" in e.lower() for e in scan.findings[0].evidence)
    assert any("td-191b4a" in n for n in scan.scan_notes)
    assert any(
        "impact.micro_repo_severity_caps.capped_rules" in n for n in scan.scan_notes
    )
    banner = build_scan_scope_banner(scan)
    assert "impact.micro_repo_severity_caps" in banner
    assert "ceiling" in banner.lower()


def test_banner_skips_micro_repo_sentence_when_no_adjustments() -> None:
    scan = ScanResult(project_name="p")
    scan.score_status = "applicable"
    scan.total_files_scanned = 50
    scan.candidate_source_files = 50
    scan.source_coverage_pct = 100.0
    scan.micro_repo_cap_findings_adjusted = 0
    banner = build_scan_scope_banner(scan)
    assert "micro-repo severity ceiling" not in banner.lower()


def test_micro_repo_cap_skips_above_file_ceiling() -> None:
    cfg = ScannerConfig(project_root=REPO_ROOT)
    cfg.impact.micro_repo_severity_caps.enabled = True
    cfg.impact.micro_repo_severity_caps.max_files_inclusive = 2
    scan = ScanResult(project_name="p")
    scan.total_files_scanned = 50
    scan.total_lines_scanned = 10_000
    scan.findings = [
        DebtFinding(
            id="m2",
            category=DebtCategory.TESTING,
            subcategory=DebtSubcategory.MISSING_TESTS,
            severity=Severity.HIGH,
            title="coverage",
            description="",
            rule="missing-tests",
            fingerprint="fp2",
            file_path="src/b.py",
        )
    ]

    ImpactAnalyzer(cfg).analyze(scan)

    assert scan.findings[0].severity == Severity.HIGH
