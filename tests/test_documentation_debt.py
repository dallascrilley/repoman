"""Focused tests for documentation debt scanner branches."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.scanners.documentation_debt import DocumentationDebtScanner


def _scanner(tmp_path: Path) -> DocumentationDebtScanner:
    cfg = ScannerConfig.default()
    cfg.project_root = tmp_path
    return DocumentationDebtScanner(cfg)


def test_inline_docs_skips_when_no_python_files(tmp_path: Path) -> None:
    scanner = _scanner(tmp_path)
    notes = [tmp_path / "readme.md"]
    notes[0].write_text("hello\n", encoding="utf-8")

    findings = scanner._scan_inline_docs(notes)  # noqa: SLF001

    assert findings == []


def test_api_docs_skips_when_not_required(tmp_path: Path) -> None:
    scanner = _scanner(tmp_path)
    scanner.config.thresholds.documentation.require_api_docs = False
    route = tmp_path / "app.py"
    route.write_text("app.get('/health')\n", encoding="utf-8")

    findings = scanner._scan_api_docs([route])  # noqa: SLF001

    assert findings == []


def test_api_docs_accept_proto_indicator(tmp_path: Path) -> None:
    scanner = _scanner(tmp_path)
    scanner.config.thresholds.documentation.require_api_docs = True
    route = tmp_path / "service.py"
    route.write_text("app.get('/health')\n", encoding="utf-8")
    proto = tmp_path / "schema.proto"
    proto.write_text("syntax = 'proto3';\n", encoding="utf-8")

    findings = scanner._scan_api_docs([route, proto])  # noqa: SLF001

    assert findings == []


def test_api_docs_accept_rest_doc_file(tmp_path: Path) -> None:
    scanner = _scanner(tmp_path)
    scanner.config.thresholds.documentation.require_api_docs = True
    route = tmp_path / "service.py"
    route.write_text("app.get('/health')\n", encoding="utf-8")
    rest = tmp_path / "API.md"
    rest.write_text("# API\n", encoding="utf-8")

    findings = scanner._scan_api_docs([route])  # noqa: SLF001

    assert findings == []


def test_api_docs_flags_routes_without_docs_for_decorator_and_app_patterns(
    tmp_path: Path,
) -> None:
    scanner = _scanner(tmp_path)
    scanner.config.thresholds.documentation.require_api_docs = True
    decorator_route = tmp_path / "decorator_api.py"
    decorator_route.write_text(
        "@app.route('/items')\ndef items():\n    return {}\n",
        encoding="utf-8",
    )
    app_route = tmp_path / "app_api.py"
    app_route.write_text(
        "app.post('/items', handler)\n",
        encoding="utf-8",
    )

    decorator_findings = scanner._scan_api_docs([decorator_route])  # noqa: SLF001
    app_findings = scanner._scan_api_docs([app_route])  # noqa: SLF001

    assert len(decorator_findings) == 1
    assert decorator_findings[0].rule == "missing-api-docs"
    assert len(app_findings) == 1
    assert app_findings[0].rule == "missing-api-docs"
