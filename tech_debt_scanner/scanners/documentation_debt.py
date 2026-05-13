"""Documentation Debt Scanner — missing, outdated, or poor documentation."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)
from tech_debt_scanner.scanners.base import BaseScanner
from tech_debt_scanner.utils.file_utils import read_file_lines
from tech_debt_scanner.utils.metrics import cap_effort_hours

if TYPE_CHECKING:
    pass


class DocumentationDebtScanner(BaseScanner):
    """Scans for documentation-related debt: missing docs, outdated docs, poor docs."""

    name = "documentation_debt"
    category = "documentation"

    # Common documentation files to check for
    DOC_FILES = [
        "README.md",
        "README.rst",
        "README.txt",
        "README",
        "CONTRIBUTING.md",
        "CONTRIBUTING.rst",
        "CHANGELOG.md",
        "CHANGELOG.rst",
        "ARCHITECTURE.md",
        "ARCHITECTURE.rst",
        "API.md",
        "docs/",
        "documentation/",
    ]

    def scan(self, files: list[Path]) -> list[DebtFinding]:
        findings: list[DebtFinding] = []

        # 1. Project-level documentation checks
        findings.extend(self._scan_project_docs())

        # 2. Inline documentation (docstrings/comments)
        findings.extend(self._scan_inline_docs(files))

        # 3. API documentation
        findings.extend(self._scan_api_docs(files))

        return findings

    # ── Project Documentation ──────────────────────────────────────────

    def _scan_project_docs(self) -> list[DebtFinding]:
        """Check for presence and quality of project-level documentation files."""
        findings: list[DebtFinding] = []
        root = self.config.project_root
        th = self.config.thresholds.documentation

        # Check README
        readme = None
        for name in ["README.md", "README.rst", "README.txt", "README"]:
            candidate = root / name
            if candidate.exists():
                readme = candidate
                break

        if not readme:
            findings.append(
                self._make_finding(
                    rule="missing-readme",
                    category=DebtCategory.DOCUMENTATION,
                    subcategory=DebtSubcategory.MISSING_DOCS,
                    severity=Severity.HIGH,
                    title="Missing README file",
                    description=(
                        "No README file found in the project root. A README is "
                        "essential for onboarding new developers and providing "
                        "project context."
                    ),
                    metrics={},
                    remediation=(
                        "Create a README.md with: project description, setup instructions, "
                        "usage examples, and links to additional documentation."
                    ),
                    effort_hours=2.0,
                )
            )
        else:
            content = readme.read_text()
            if len(content.strip()) < th.min_readme_length:
                findings.append(
                    self._make_finding(
                        rule="minimal-readme",
                        category=DebtCategory.DOCUMENTATION,
                        subcategory=DebtSubcategory.POOR_DOCS,
                        severity=Severity.MEDIUM,
                        title=f"Minimal README: {len(content.strip())} chars (target: {th.min_readme_length})",
                        description=(
                            f"The README is only {len(content.strip())} characters. "
                            f"A proper README should include setup, usage, and architecture "
                            f"information."
                        ),
                        file_path=str(readme),
                        metrics={
                            "readme_length": len(content.strip()),
                            "target": th.min_readme_length,
                        },
                        remediation=(
                            "Expand the README with: project overview, prerequisites, "
                            "installation, quick start, API reference, and contributing guide."
                        ),
                        effort_hours=1.0,
                    )
                )

        # Check CONTRIBUTING
        if th.require_contributing:
            has_contributing = any(
                (root / name).exists()
                for name in ["CONTRIBUTING.md", "CONTRIBUTING.rst"]
            )
            if not has_contributing:
                findings.append(
                    self._make_finding(
                        rule="missing-contributing",
                        category=DebtCategory.DOCUMENTATION,
                        subcategory=DebtSubcategory.MISSING_DOCS,
                        severity=Severity.LOW,
                        title="Missing CONTRIBUTING guide",
                        description=(
                            "No CONTRIBUTING.md found. A contributing guide helps "
                            "external contributors understand project conventions."
                        ),
                        metrics={},
                        remediation=(
                            "Create CONTRIBUTING.md with: code style, PR process, "
                            "testing requirements, and commit conventions."
                        ),
                        effort_hours=1.0,
                    )
                )

        # Check architecture docs
        if th.require_architecture_docs:
            has_arch = (
                any(
                    (root / name).exists()
                    for name in [
                        "ARCHITECTURE.md",
                        "ARCHITECTURE.rst",
                        "docs/architecture.md",
                    ]
                )
                or (root / "docs").is_dir()
            )
            if not has_arch:
                findings.append(
                    self._make_finding(
                        rule="missing-arch-docs",
                        category=DebtCategory.DOCUMENTATION,
                        subcategory=DebtSubcategory.MISSING_DOCS,
                        severity=Severity.MEDIUM,
                        title="Missing architecture documentation",
                        description=(
                            "No ARCHITECTURE.md or docs/ directory found. Architecture "
                            "docs are crucial for understanding system design decisions."
                        ),
                        metrics={},
                        remediation=(
                            "Create ARCHITECTURE.md covering: system overview, component "
                            "diagrams, data flow, key design decisions, and ADRs."
                        ),
                        effort_hours=4.0,
                    )
                )

        return findings

    # ── Inline Documentation ───────────────────────────────────────────

    def _scan_inline_docs(self, files: list[Path]) -> list[DebtFinding]:
        """Check inline documentation quality: docstrings, comments."""
        findings: list[DebtFinding] = []
        th = self.config.thresholds.documentation

        # Focus on Python files (most straightforward docstring analysis)
        py_files = [f for f in files if f.suffix == ".py"]
        if not py_files:
            return findings

        total_functions = 0
        functions_with_docs = 0
        poorly_documented_files: list[str] = []

        for fp in py_files:
            text = "".join(read_file_lines(fp))

            # Find function definitions
            func_matches = list(re.finditer(r"def\s+(\w+)\s*\(", text))
            if not func_matches:
                continue

            file_funcs = len(func_matches)
            file_doc_funcs = 0

            for match in func_matches:
                # Check if there's a docstring after the function definition
                start = match.end()
                # Find the colon and then the next non-blank line
                rest = text[start : start + 500]
                # Look for docstring (triple-quoted string) within the next few lines
                if re.search(r'["\']{3}', rest[:200]):
                    file_doc_funcs += 1

            total_functions += file_funcs
            functions_with_docs += file_doc_funcs

            # Flag files with poor docstring coverage
            if file_funcs >= 3:
                file_pct = (file_doc_funcs / file_funcs) * 100
                if file_pct < th.min_docstring_pct:
                    poorly_documented_files.append(str(fp))

        if total_functions > 0:
            doc_pct = round((functions_with_docs / total_functions) * 100, 1)
            if doc_pct < th.min_docstring_pct:
                findings.append(
                    self._make_finding(
                        rule="low-docstrings",
                        category=DebtCategory.DOCUMENTATION,
                        subcategory=DebtSubcategory.POOR_DOCS,
                        severity=(Severity.HIGH if doc_pct < 20 else Severity.MEDIUM),
                        title=f"Low docstring coverage: {doc_pct}% ({functions_with_docs}/{total_functions})",
                        description=(
                            f"Only {functions_with_docs} out of {total_functions} functions "
                            f"have docstrings ({doc_pct}%). Target is {th.min_docstring_pct}%. "
                            f"Docstrings are essential for IDE support and API documentation."
                        ),
                        metrics={
                            "functions_with_docs": functions_with_docs,
                            "total_functions": total_functions,
                            "coverage_pct": doc_pct,
                            "target": th.min_docstring_pct,
                            "worst_files": poorly_documented_files[:10],
                        },
                        remediation=(
                            "Add docstrings to public functions. Follow Google/NumPy "
                            "style with: description, Args, Returns, Raises."
                        ),
                        effort_hours=cap_effort_hours(
                            (total_functions - functions_with_docs) * 0.15
                        ),
                    )
                )

        return findings

    # ── API Documentation ──────────────────────────────────────────────

    def _scan_api_docs(self, files: list[Path]) -> list[DebtFinding]:
        """Check for API documentation."""
        findings: list[DebtFinding] = []
        root = self.config.project_root
        th = self.config.thresholds.documentation

        if not th.require_api_docs:
            return findings

        # Check for common API documentation patterns
        api_doc_indicators = {
            "openapi": ["openapi.yaml", "openapi.yml", "openapi.json", "swagger.yaml"],
            "graphql": ["schema.graphql", "schema.gql"],
            "grpc": [".proto"],
            "rest_docs": ["api.md", "API.md", "docs/api/"],
        }

        has_api_docs = False
        for category, indicators in api_doc_indicators.items():
            for indicator in indicators:
                if indicator.startswith("."):
                    # Check for any file with this extension
                    for fp in files:
                        if fp.suffix == indicator:
                            has_api_docs = True
                            break
                else:
                    if (root / indicator).exists():
                        has_api_docs = True
                        break

        # Check if there are API-like routes defined (suggests API exists)
        has_api_routes = False
        for fp in files:
            text = "".join(read_file_lines(fp))
            if re.search(
                r"@(?:app|router|bp|blueprint)\.(?:route|get|post|put|delete)", text
            ):
                has_api_routes = True
                break
            if re.search(r"app\.(?:get|post|put|delete|patch)\(", text):
                has_api_routes = True
                break

        if has_api_routes and not has_api_docs:
            findings.append(
                self._make_finding(
                    rule="missing-api-docs",
                    category=DebtCategory.DOCUMENTATION,
                    subcategory=DebtSubcategory.MISSING_DOCS,
                    severity=Severity.HIGH,
                    title="API routes detected but no API documentation found",
                    description=(
                        "The codebase contains API route definitions but no corresponding "
                        "API documentation (OpenAPI spec, GraphQL schema, or API docs). "
                        "This makes it difficult for consumers to understand the API."
                    ),
                    metrics={},
                    remediation=(
                        "Generate API documentation. Options: FastAPI auto-docs, "
                        "OpenAPI/Swagger spec, GraphQL introspection, or manual API docs."
                    ),
                    effort_hours=8.0,
                )
            )

        return findings
