"""HTML reporter smoke tests."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner
from tech_debt_scanner.models import ScanResult
from tech_debt_scanner.reporters.html import HTMLReporter


def _scan_self() -> ScanResult:
    config = ScannerConfig()
    config.project_root = Path(__file__).resolve().parents[1]
    scanner = TechDebtScanner(config)
    return scanner.run()


def test_html_reporter_renders_self_contained_document(tmp_path: Path) -> None:
    result = _scan_self()
    out = tmp_path / "report.html"
    doc = HTMLReporter().report(result, out)
    assert out.exists()
    assert doc.startswith("<!doctype html>")
    # core sections
    assert "<h1>Technical Debt Report</h1>" in doc
    assert "Executive Summary" in doc
    assert "Remediation Roadmap" in doc
    assert "Roadmap Calibration" in doc
    # CSS is inlined (self-contained — no external assets)
    assert "<style>" in doc and "font-variant-numeric" in doc
    # No external links to stylesheets / scripts
    assert "<link" not in doc.lower() or "stylesheet" not in doc.lower()
    assert "<script" not in doc.lower()


def test_html_reporter_escapes_html_in_titles(tmp_path: Path) -> None:
    """User-content (titles, paths) must be escaped to prevent XSS in a report
    that may be opened in a browser by downstream consumers."""
    result = _scan_self()
    # Inject a hostile title onto one finding
    if result.findings:
        result.findings[0].title = "<script>alert('xss')</script>oops"
    doc = HTMLReporter().report(result, tmp_path / "r.html")
    assert "<script>alert" not in doc
    assert "&lt;script&gt;alert" in doc


def test_html_reporter_roadmap_phase_columns(tmp_path: Path) -> None:
    result = _scan_self()
    doc = HTMLReporter().report(result, tmp_path / "r.html")
    # Roadmap table has phase labels
    assert "Week 1-2" in doc
    assert "Month 1-3" in doc
    assert "Quarter 2-4" in doc
