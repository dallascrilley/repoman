"""Architecture Debt Scanner — dependency issues, design flaws, technology debt."""

from __future__ import annotations

import json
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
from tech_debt_scanner.utils.file_utils import LanguageDetector, read_file_lines
from tech_debt_scanner.utils.metrics import cap_effort_hours

if TYPE_CHECKING:
    pass

# Top-level stdlib-ish names often colliding with local ``logging.py``, ``socket.py``, … .
_PYTHON_STDLIB_TOP_LEVEL_COLLISION_HINTS = frozenset(
    {
        "abc",
        "argparse",
        "asyncio",
        "base64",
        "collections",
        "contextlib",
        "copy",
        "csv",
        "ctypes",
        "dataclasses",
        "datetime",
        "enum",
        "functools",
        "hashlib",
        "importlib",
        "io",
        "itertools",
        "json",
        "logging",
        "math",
        "operator",
        "os",
        "pathlib",
        "pickle",
        "random",
        "re",
        "secrets",
        "select",
        "shlex",
        "shutil",
        "signal",
        "socket",
        "ssl",
        "statistics",
        "string",
        "struct",
        "subprocess",
        "sys",
        "tempfile",
        "textwrap",
        "threading",
        "time",
        "typing",
        "urllib",
        "uuid",
        "warnings",
        "weakref",
        "xml",
        "zipfile",
    }
)


class ArchitectureDebtScanner(BaseScanner):
    """Scans for architecture-level debt: dependency issues, design flaws, technology debt."""

    name = "architecture_debt"
    category = "architecture"

    def scan(self, files: list[Path]) -> list[DebtFinding]:
        findings: list[DebtFinding] = []

        # 1. Dependency health
        findings.extend(self._scan_dependencies())

        # 2. Design flaws
        findings.extend(self._scan_design_flaws(files))

        # 3. Technology debt
        findings.extend(self._scan_technology_debt(files))

        # 4. Import analysis (circular deps, layering)
        findings.extend(self._scan_imports(files))

        return findings

    # ── Dependency Health ──────────────────────────────────────────────

    def _scan_dependencies(self) -> list[DebtFinding]:
        """Check dependency health for various package managers."""
        findings: list[DebtFinding] = []
        root = self.config.project_root

        # Python: requirements.txt
        req_file = root / "requirements.txt"
        if req_file.exists():
            findings.extend(self._check_requirements(req_file))

        # Python: pyproject.toml dependencies
        pyproject = root / "pyproject.toml"
        if pyproject.exists():
            findings.extend(self._check_pyproject_deps(pyproject))

        # JavaScript/TypeScript: package.json
        pkg_json = root / "package.json"
        if pkg_json.exists():
            findings.extend(self._check_package_json(pkg_json))

        # Rust: Cargo.toml
        cargo = root / "Cargo.toml"
        if cargo.exists():
            findings.extend(self._check_cargo(cargo))

        # Go: go.mod
        go_mod = root / "go.mod"
        if go_mod.exists():
            findings.extend(self._check_gomod(go_mod))

        # Ruby: Gemfile
        gemfile = root / "Gemfile"
        if gemfile.exists():
            findings.extend(self._check_gemfile(gemfile))

        return findings

    def _check_requirements(self, req_file: Path) -> list[DebtFinding]:
        """Check Python requirements.txt for unpinned or outdated deps."""
        findings: list[DebtFinding] = []
        lines = read_file_lines(req_file)

        unpinned = []
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#") and not line.startswith("-"):
                # Check if version is pinned with ==
                if "==" not in line and ">=" not in line and "<=" not in line:
                    if "http" not in line and "git+" not in line:
                        unpinned.append(line.split()[0] if " " in line else line)

        if unpinned:
            findings.append(
                self._make_finding(
                    rule="unpinned-deps",
                    category=DebtCategory.ARCHITECTURE,
                    subcategory=DebtSubcategory.DEPENDENCY_ISSUES,
                    severity=Severity.HIGH,
                    title=f"Unpinned dependencies in requirements.txt ({len(unpinned)} packages)",
                    description=(
                        f"{len(unpinned)} dependencies are not pinned to a specific version. "
                        f"This can lead to non-deterministic builds and unexpected breakage: "
                        f"{', '.join(unpinned[:10])}"
                    ),
                    file_path=str(req_file),
                    metrics={
                        "unpinned_count": len(unpinned),
                        "unpinned_packages": unpinned[:20],
                    },
                    remediation=(
                        "Pin all dependencies to exact versions using `pip freeze > requirements.txt`. "
                        "Consider using a lock file (poetry.lock, Pipfile.lock) for deterministic builds."
                    ),
                    effort_hours=cap_effort_hours(len(unpinned) * 0.2),
                )
            )

        return findings

    def _check_pyproject_deps(self, pyproject: Path) -> list[DebtFinding]:
        """Check pyproject.toml dependencies."""
        findings: list[DebtFinding] = []
        try:
            text = pyproject.read_text()
            # Count dependencies to gauge project size
            dep_count = len(re.findall(r'"[\w-]+(?:\[[\w,\s]+\])?\s*[><=~!]', text))
            if dep_count > 50:
                findings.append(
                    self._make_finding(
                        rule="large-dep-footprint",
                        category=DebtCategory.ARCHITECTURE,
                        subcategory=DebtSubcategory.DEPENDENCY_ISSUES,
                        severity=Severity.LOW,
                        title=f"Large dependency footprint: {dep_count}+ packages",
                        description=(
                            f"Project has {dep_count}+ dependencies. A large dependency "
                            f"footprint increases supply chain risk, build times, and "
                            f"upgrade burden."
                        ),
                        file_path=str(pyproject),
                        metrics={"estimated_dependency_count": dep_count},
                        remediation=(
                            "Audit dependencies for unused or unnecessary packages. "
                            "Consider replacing heavy dependencies with lighter alternatives."
                        ),
                        effort_hours=2.0,
                    )
                )
        except Exception:
            pass
        return findings

    def _check_package_json(self, pkg_json: Path) -> list[DebtFinding]:
        """Check Node.js package.json for dependency issues."""
        findings: list[DebtFinding] = []
        try:
            data = json.loads(pkg_json.read_text())
            deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}

            # Check for deprecated or outdated version patterns
            deprecated = []
            for name, version in deps.items():
                v = str(version)
                if v.startswith("file:") or v.startswith("github:"):
                    deprecated.append(f"{name} ({v})")

            if deprecated:
                findings.append(
                    self._make_finding(
                        rule="non-registry-deps",
                        category=DebtCategory.ARCHITECTURE,
                        subcategory=DebtSubcategory.DEPENDENCY_ISSUES,
                        severity=Severity.MEDIUM,
                        title="Non-registry dependencies in package.json",
                        description=(
                            f"{len(deprecated)} dependencies point to files or GitHub repos "
                            f"instead of the npm registry: {', '.join(deprecated[:5])}"
                        ),
                        file_path=str(pkg_json),
                        metrics={
                            "non_registry_count": len(deprecated),
                            "dependencies": deprecated[:10],
                        },
                        remediation=(
                            "Publish internal packages to a private registry or use "
                            "npm's `overrides`/`resolutions` for patched packages."
                        ),
                        effort_hours=2.0,
                    )
                )

            # Version range check (too loose)
            loose_versions = [
                f"{n}@{v}" for n, v in deps.items() if str(v).startswith("^")
            ]
            if len(loose_versions) > 10:
                findings.append(
                    self._make_finding(
                        rule="loose-versions",
                        category=DebtCategory.ARCHITECTURE,
                        subcategory=DebtSubcategory.DEPENDENCY_ISSUES,
                        severity=Severity.LOW,
                        title=f"Loose version ranges: {len(loose_versions)} caret-ranged deps",
                        description=(
                            f"{len(loose_versions)} dependencies use caret (^) ranges, "
                            f"which can pull in breaking minor/patch changes. "
                            f"Consider using a lockfile (package-lock.json, yarn.lock)."
                        ),
                        file_path=str(pkg_json),
                        metrics={"loose_version_count": len(loose_versions)},
                        remediation=(
                            "Ensure a lockfile is committed and CI uses `npm ci` "
                            "instead of `npm install` for deterministic builds."
                        ),
                        effort_hours=0.5,
                    )
                )

        except Exception:
            pass
        return findings

    def _check_cargo(self, cargo: Path) -> list[DebtFinding]:
        findings: list[DebtFinding] = []
        try:
            text = cargo.read_text()
            if 'git = "' in text or "git = '" in text:
                git_deps = len(re.findall(r'git\s*=\s*"', text))
                findings.append(
                    self._make_finding(
                        rule="git-deps",
                        category=DebtCategory.ARCHITECTURE,
                        subcategory=DebtSubcategory.DEPENDENCY_ISSUES,
                        severity=Severity.LOW,
                        title=f"Git-based dependencies in Cargo.toml ({git_deps} found)",
                        description=(
                            f"Found {git_deps} git-based dependencies. These can make "
                            f"builds non-reproducible if not pinned to a specific revision."
                        ),
                        file_path=str(cargo),
                        metrics={"git_dependency_count": git_deps},
                        remediation="Pin git dependencies to specific revisions or tags.",
                        effort_hours=1.0,
                    )
                )
        except Exception:
            pass
        return findings

    def _check_gomod(self, go_mod: Path) -> list[DebtFinding]:
        findings: list[DebtFinding] = []
        try:
            text = go_mod.read_text()
            replace_count = len(re.findall(r"^replace\s+", text, re.MULTILINE))
            if replace_count > 5:
                findings.append(
                    self._make_finding(
                        rule="many-replaces",
                        category=DebtCategory.ARCHITECTURE,
                        subcategory=DebtSubcategory.DEPENDENCY_ISSUES,
                        severity=Severity.LOW,
                        title=f"Many replace directives in go.mod ({replace_count})",
                        description=(
                            f"Found {replace_count} replace directives. These may indicate "
                            f"dependency patches that could be upstreamed."
                        ),
                        file_path=str(go_mod),
                        metrics={"replace_count": replace_count},
                        remediation=(
                            "Review replace directives. Upstream patches where possible "
                            "to reduce maintenance burden."
                        ),
                        effort_hours=1.0,
                    )
                )
        except Exception:
            pass
        return findings

    def _check_gemfile(self, gemfile: Path) -> list[DebtFinding]:
        findings: list[DebtFinding] = []
        try:
            text = gemfile.read_text()
            git_gems = len(re.findall(r"gem\s+['\"][\w-]+['\"].*git:", text))
            if git_gems > 0:
                findings.append(
                    self._make_finding(
                        rule="git-gems",
                        category=DebtCategory.ARCHITECTURE,
                        subcategory=DebtSubcategory.DEPENDENCY_ISSUES,
                        severity=Severity.LOW,
                        title=f"Git-based gems in Gemfile ({git_gems} found)",
                        description=f"{git_gems} gems installed from git sources.",
                        file_path=str(gemfile),
                        metrics={"git_gem_count": git_gems},
                        remediation="Pin git-based gems to specific refs for reproducibility.",
                        effort_hours=0.5,
                    )
                )
        except Exception:
            pass
        return findings

    # ── Design Flaws ───────────────────────────────────────────────────

    def _scan_design_flaws(self, files: list[Path]) -> list[DebtFinding]:
        """Detect architectural design issues."""
        findings: list[DebtFinding] = []
        root = self.config.project_root

        # Check for monolithic structure indicators
        # A single src/ or app/ directory with no sub-modules
        for inc_dir in self.config.include_dirs:
            dir_path = root / inc_dir
            if not dir_path.exists():
                continue

            # Count immediate children — mostly files = monolithic
            immediate_files = sum(1 for p in dir_path.iterdir() if p.is_file())
            immediate_dirs = sum(1 for p in dir_path.iterdir() if p.is_dir())

            if immediate_files > 20 and immediate_dirs < 3:
                findings.append(
                    self._make_finding(
                        rule="monolith-structure",
                        category=DebtCategory.ARCHITECTURE,
                        subcategory=DebtSubcategory.DESIGN_FLAWS,
                        severity=Severity.MEDIUM,
                        title=f"Potential monolith: {inc_dir}/ has {immediate_files} files in root",
                        description=(
                            f"The {inc_dir}/ directory has {immediate_files} files with only "
                            f"{immediate_dirs} subdirectories. This flat structure suggests "
                            f"a monolithic design without clear module boundaries."
                        ),
                        file_path=str(dir_path),
                        metrics={
                            "files_in_root": immediate_files,
                            "subdirectories": immediate_dirs,
                        },
                        remediation=(
                            f"Organize {inc_dir}/ into domain-focused subdirectories. "
                            f"Define clear module boundaries with well-defined interfaces."
                        ),
                        effort_hours=cap_effort_hours(immediate_files * 0.2),
                    )
                )

        # Check for missing architectural layers
        common_layers = {
            "models",
            "services",
            "utils",
            "controllers",
            "views",
            "routes",
        }
        found_layers = set()
        for inc_dir in self.config.include_dirs:
            dir_path = root / inc_dir
            if dir_path.exists():
                for subdir in dir_path.iterdir():
                    if subdir.is_dir():
                        found_layers.add(subdir.name.lower())

        missing = common_layers - found_layers
        if len(found_layers) > 0 and len(missing) > 3:
            # Only flag if there's SOME structure but key layers missing
            pass  # This is too opinionated; skip for now

        return findings

    # ── Technology Debt ────────────────────────────────────────────────

    def _scan_technology_debt(self, files: list[Path]) -> list[DebtFinding]:
        """Detect outdated technology usage."""
        findings: list[DebtFinding] = []

        # Check for Python 2 patterns. Keep matches statement-shaped so help/doc strings
        # mentioning "print ..." do not get flagged as legacy syntax.
        py2_patterns = {
            r"(?m)^\s*print\s+[^\(\n][^\n]*$": "Python 2 print statement (use print() function)",
            r"except\s+\w+\s*,\s*\w+": "Python 2 exception syntax (use 'except X as e')",
            r"\.has_key\(": "Python 2 dict.has_key() (use 'in' operator)",
            r"unicode\(": "Python 2 unicode() call",
        }

        # Check for deprecated Node.js patterns
        js_patterns = {
            r"var\s+\w+\s*=": "Use of 'var' keyword (prefer 'const' or 'let')",
            r"\.then\s*\(": "Promise .then() chaining (consider async/await)",
            r"require\s*\(": "CommonJS require() (consider ES modules)",
        }

        # Check for deprecated patterns in scanned files
        for file_path in files:
            text = "".join(read_file_lines(file_path))
            lang = LanguageDetector.detect(file_path)

            if lang == "python":
                for pattern, desc in py2_patterns.items():
                    matches = re.findall(pattern, text, re.MULTILINE)
                    if len(matches) > 3:
                        findings.append(
                            self._make_finding(
                                rule="legacy-pattern",
                                category=DebtCategory.ARCHITECTURE,
                                subcategory=DebtSubcategory.TECHNOLOGY_DEBT,
                                severity=Severity.MEDIUM,
                                title=f"Legacy pattern: {desc} ({len(matches)} occurrences)",
                                description=(
                                    f"Found {len(matches)} instances of deprecated "
                                    f"patterns in {file_path.name}: {desc}"
                                ),
                                file_path=str(file_path),
                                metrics={"occurrences": len(matches), "pattern": desc},
                                remediation="Update code to use modern Python 3 patterns.",
                                effort_hours=cap_effort_hours(len(matches) * 0.2),
                            )
                        )

            elif lang in ("javascript", "typescript"):
                for pattern, desc in js_patterns.items():
                    matches = re.findall(pattern, text, re.MULTILINE)
                    if len(matches) > 5:
                        findings.append(
                            self._make_finding(
                                rule="legacy-js",
                                category=DebtCategory.ARCHITECTURE,
                                subcategory=DebtSubcategory.TECHNOLOGY_DEBT,
                                severity=Severity.LOW,
                                title=f"Modernization opportunity: {desc} ({len(matches)} uses)",
                                description=(
                                    f"Found {len(matches)} uses of legacy JS patterns "
                                    f"in {file_path.name}."
                                ),
                                file_path=str(file_path),
                                metrics={"occurrences": len(matches), "pattern": desc},
                                remediation="Modernize code to use current best practices.",
                                effort_hours=cap_effort_hours(len(matches) * 0.1),
                            )
                        )

        return findings

    # ── Import Analysis ────────────────────────────────────────────────

    def _scan_imports(self, files: list[Path]) -> list[DebtFinding]:
        """Analyze imports for potential issues."""
        findings: list[DebtFinding] = []

        # Build import graph for Python files
        py_files = [f for f in files if f.suffix == ".py"]
        if len(py_files) < 2:
            return findings

        imports: dict[str, set[str]] = {}
        for fp in py_files:
            text = "".join(read_file_lines(fp))
            imported = set()
            for match in re.finditer(
                r"^(?:from\s+(\S+)\s+import|import\s+(\S+))", text, re.MULTILINE
            ):
                mod = match.group(1) or match.group(2)
                if mod:
                    imported.add(mod.split(".")[0])
            imports[str(fp)] = imported

        dedupe_pairs: set[tuple[str, str, str]] = set()

        def _normalize_path(pth: Path) -> str:
            try:
                return str(pth.resolve())
            except OSError:
                return str(pth)

        # Detect potential circular dependency indicators — two distinct Python files where
        # A imports a top chunk matching B's stem while B pulls from A's namespace.
        for file_a_str, imports_a in imports.items():
            path_a = Path(file_a_str)
            base_a = path_a.stem
            for imp in imports_a:
                if imp in _PYTHON_STDLIB_TOP_LEVEL_COLLISION_HINTS and base_a == imp:
                    continue

                for file_b_str, imports_b_other in imports.items():
                    path_b = Path(file_b_str)
                    if _normalize_path(path_a) == _normalize_path(path_b):
                        continue
                    if path_b.stem != imp:
                        continue
                    if (
                        imp in _PYTHON_STDLIB_TOP_LEVEL_COLLISION_HINTS
                        and path_b.stem == imp
                    ):
                        continue
                    if base_a not in imports_b_other:
                        continue
                    # Client imports ``logging`` (stdlib token) while this repo names a module
                    # ``logging.py`` — symmetrical false positive versus stdlib-named file stems.
                    if (
                        path_a.stem in _PYTHON_STDLIB_TOP_LEVEL_COLLISION_HINTS
                        and path_a.stem in imports_b_other
                    ):
                        continue

                    key = tuple(
                        sorted((_normalize_path(path_a), _normalize_path(path_b)))
                    ) + (imp,)
                    if key in dedupe_pairs:
                        continue
                    dedupe_pairs.add(key)

                    findings.append(
                        self._make_finding(
                            rule="circular-deps",
                            category=DebtCategory.ARCHITECTURE,
                            subcategory=DebtSubcategory.DESIGN_FLAWS,
                            severity=Severity.HIGH,
                            title=(
                                f"Potential circular dependency: {path_a.name} ↔ {path_b.name}"
                            ),
                            description=(
                                f"{path_a.name} imports from {imp}, "
                                f"and {path_b.name} imports from {base_a}. "
                                f"This suggests a circular dependency."
                            ),
                            file_path=str(path_a),
                            metrics={
                                "file_a": path_a.name,
                                "file_b": path_b.name,
                            },
                            remediation=(
                                "Break the circular dependency by extracting shared "
                                "interfaces into a separate module, using dependency "
                                "inversion, or merging the interdependent modules."
                            ),
                            effort_hours=4.0,
                        )
                    )

        return findings
