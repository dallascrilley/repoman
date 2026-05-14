"""Tests for low-signal confidence tier downgrades."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    ScanResult,
    Severity,
)


def test_low_signal_scan_downgrades_repo_wide_heuristics_to_advisory(
    tmp_path: Path,
) -> None:
    (tmp_path / ".env").write_text("SECRET=1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    scanner = TechDebtScanner(cfg)

    result = scanner.run()

    assert result.scan_quality == "low"
    assert result.findings == []
    assert any(
        "skipped all file-based scanners" in n.lower().replace("*", "") for n in result.scan_notes
    )


def test_with_py_sources_repo_wide_heuristics_still_execute(
    tmp_path: Path,
) -> None:
    """Non-empty corpus runs scanners — unlike zero-file scope where they are skipped."""
    (tmp_path / "svc").mkdir()
    (tmp_path / "svc" / "__init__.py").write_text("\"\"\"pkg\"\"\"\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["svc"],
        include_extensions=[".py"],
        history_enabled=False,
    )
    scanner = TechDebtScanner(cfg)
    result = scanner.run()

    assert result.scan_quality == "high"
    assert result.total_files_scanned == 1
    assert len(result.findings) > 0
    assert any(f.rule == "missing-contributing" for f in result.findings)


def test_confidence_tiering_hooks_apply_for_low_quality_with_findings(tmp_path: Path) -> None:
    """Confidence tier helper still downgrades heuristic rules once scan_quality is low."""
    cfg = ScannerConfig(project_root=tmp_path)
    orch = TechDebtScanner(cfg)

    result = ScanResult(project_name="p")
    result.scan_quality = "low"
    result.findings.append(
        DebtFinding(
            id="f",
            category=DebtCategory.INFRASTRUCTURE,
            subcategory=DebtSubcategory.MONITORING,
            severity=Severity.HIGH,
            title="Monitoring",
            description="",
            rule="no-monitoring",
            fingerprint="fp",
            confidence=0.95,
        )
    )

    orch._apply_confidence_tiers(result)

    finding = result.findings[0]
    assert finding.is_advisory is True
    assert any(
        "low-signal confidence tiering" in n.lower() for n in result.scan_notes
    )


def test_low_signal_downgrades_no_ci_rule(tmp_path: Path) -> None:
    cfg = ScannerConfig(project_root=tmp_path)
    orch = TechDebtScanner(cfg)
    result = ScanResult(project_name="p")
    result.scan_quality = "low"
    result.findings.append(
        DebtFinding(
            id="f-ci",
            category=DebtCategory.INFRASTRUCTURE,
            subcategory=DebtSubcategory.CI_CD,
            severity=Severity.HIGH,
            title="No CI",
            description="",
            rule="no-ci",
            fingerprint="fp-ci",
            confidence=0.95,
        )
    )

    orch._apply_confidence_tiers(result)

    assert result.findings[0].is_advisory is True
