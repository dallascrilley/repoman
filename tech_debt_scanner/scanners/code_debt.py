"""Code Debt Scanner — detects duplication, complexity, and structural issues."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)
from tech_debt_scanner.scanners.base import BaseScanner
from tech_debt_scanner.utils.file_utils import (
    LanguageDetector,
    extract_code_snippet,
    read_file_lines,
)
from tech_debt_scanner.utils.metrics import (
    calculate_cyclomatic_complexity,
    calculate_nesting_depth,
    cap_effort_hours,
    count_lines,
    detect_duplicates,
    effort_hours_from_cyclomatic_complexity,
    effort_hours_from_duplicated_lines,
)
from tech_debt_scanner.utils.remediation_suggestions import suggest_extractions

if TYPE_CHECKING:
    pass


class CodeDebtScanner(BaseScanner):
    """Scans for code-level technical debt: duplication, complexity, and structure."""

    name = "code_debt"
    category = "code"

    def scan(self, files: list[Path]) -> list[DebtFinding]:
        findings: list[DebtFinding] = []

        # 1. Duplicate code detection
        findings.extend(self._scan_duplication(files))

        # 2. Complexity analysis
        findings.extend(self._scan_complexity(files))

        # 3. Structural issues
        findings.extend(self._scan_structure(files))

        # 4. Code smell detection
        findings.extend(self._scan_code_smells(files))

        return findings

    # ── Duplication Detection ──────────────────────────────────────────

    def _scan_duplication(self, files: list[Path]) -> list[DebtFinding]:
        findings: list[DebtFinding] = []
        th = self.config.thresholds.duplication

        dup_blocks = detect_duplicates(
            files,
            min_block_lines=th.min_block_lines,
            similarity_threshold=th.similarity_threshold,
        )

        if not dup_blocks:
            return findings

        # Aggregate by file pair to avoid flooding
        affected_files: set[str] = set()
        for d in dup_blocks:
            affected_files.add(d["file_a"])
            affected_files.add(d["file_b"])

        # Group duplicates by rough location (directory)
        dir_groups: dict[str, list[dict]] = {}
        for d in dup_blocks:
            dir_a = str(Path(d["file_a"]).parent)
            dir_b = str(Path(d["file_b"]).parent)
            key = " ↔ ".join(sorted([dir_a, dir_b]))
            if key not in dir_groups:
                dir_groups[key] = []
            dir_groups[key].append(d)

        # Report per directory group
        for dir_key, blocks in dir_groups.items():
            lines_dup = sum(b["lines"] for b in blocks)
            if lines_dup < th.min_block_lines:
                continue

            severity = (
                Severity.CRITICAL
                if lines_dup > 500
                else (
                    Severity.HIGH
                    if lines_dup > 200
                    else Severity.MEDIUM
                    if lines_dup > 50
                    else Severity.LOW
                )
            )

            # Find representative file
            sample = blocks[0]
            findings.append(
                self._make_finding(
                    category=DebtCategory.CODE,
                    subcategory=DebtSubcategory.DUPLICATION,
                    severity=severity,
                    title=f"Duplicate code: {lines_dup} lines between {dir_key}",
                    description=(
                        f"Found {len(blocks)} duplicated blocks totaling {lines_dup} "
                        f"lines across {len(affected_files)} files. "
                        f"Duplication increases maintenance burden — bug fixes must be "
                        f"applied in multiple places."
                    ),
                    file_path=str(sample["file_a"]),
                    line_start=sample["line_a"],
                    metrics={
                        "total_duplicate_lines": lines_dup,
                        "duplicate_blocks": len(blocks),
                        "affected_files": len(affected_files),
                        "affected_files_list": sorted(affected_files)[:20],
                        "estimated_waste_hours_per_month": round(lines_dup * 0.02, 1),
                    },
                    remediation=(
                        f"Extract shared logic into a common module or utility function. "
                        f"Start with the largest block ({blocks[0]['lines']} lines in "
                        f"{Path(blocks[0]['file_a']).name}:{blocks[0]['line_a']})."
                    ),
                    effort_hours=effort_hours_from_duplicated_lines(float(lines_dup)),
                    rule="duplication",
                    confidence=0.85,
                    evidence=[
                        f"Similarity threshold: {th.similarity_threshold}",
                        f"Min block lines: {th.min_block_lines}",
                        f"Duplicate blocks found: {len(blocks)}",
                        f"Sample block: {Path(sample['file_a']).name}:{sample['line_a']} ↔ {Path(sample['file_b']).name}:{sample['line_b']}",
                    ],
                )
            )

        return findings

    # ── Complexity Analysis ────────────────────────────────────────────

    def _scan_complexity(self, files: list[Path]) -> list[DebtFinding]:
        findings: list[DebtFinding] = []
        th = self.config.thresholds.complexity

        for file_path in files:
            complexity_scope = (
                "test" if self._is_test_related_file(file_path) else "production"
            )
            lines = read_file_lines(file_path)
            if not lines:
                continue

            language = LanguageDetector.detect(file_path)
            line_count = count_lines(lines)

            # Skip generated/minified files
            if line_count["total"] > 5000:
                findings.append(
                    self._make_finding(
                        category=DebtCategory.CODE,
                        subcategory=DebtSubcategory.COMPLEXITY,
                        severity=Severity.HIGH,
                        title=f"Very large file: {file_path.name} ({line_count['total']} lines)",
                        description=(
                            f"{file_path.name} exceeds 5,000 lines. Files this large are "
                            f"difficult to understand, test, and maintain. "
                            f"Consider splitting into smaller modules."
                        ),
                        file_path=str(file_path),
                        metrics={"total_lines": line_count["total"]},
                        remediation=(
                            f"Split {file_path.name} into focused modules by responsibility. "
                            f"Start by identifying distinct concerns within the file."
                        ),
                        effort_hours=cap_effort_hours(line_count["total"] * 0.02),
                        rule="oversized-file",
                        confidence=0.95,
                        complexity_scope=complexity_scope,
                        evidence=[
                            f"File line count: {line_count['total']} (threshold: 5000)",
                        ],
                    )
                )
                continue

            # Calculate complexity
            try:
                complexity = calculate_cyclomatic_complexity(lines, language)
            except Exception:
                continue

            max_func = complexity.get("max_function_complexity", 0)
            avg_func = complexity.get("avg_function_complexity", 0)

            # Flag high-complexity functions
            per_func = complexity.get("per_function", {})
            per_func_lines = complexity.get("per_function_lines", {})
            for func_name, func_cc in per_func.items():
                if func_cc > th.max_per_function:
                    severity = (
                        Severity.CRITICAL
                        if func_cc > 30
                        else Severity.HIGH
                        if func_cc > 20
                        else Severity.MEDIUM
                    )
                    if self._is_test_related_file(file_path):
                        # Test complexity is still signal, but not as urgent as
                        # equivalent production-path complexity.
                        severity = self._downgrade_severity(severity)
                    line_info = per_func_lines.get(func_name, {})
                    func_start = line_info.get("start_line")
                    func_end = line_info.get("end_line")
                    snippet = extract_code_snippet(
                        lines, func_start, func_end, max_lines=15
                    )
                    suggestions = suggest_extractions(
                        lines, func_name, func_start, func_end, max_suggestions=3
                    )
                    remediation = (
                        f"Refactor {func_name}() by extracting sub-functions for each "
                        f"branch of logic. Aim for CC <= {th.max_per_function}."
                    )
                    if suggestions:
                        remediation += "\n\nSuggested extractions:\n"
                        for s in suggestions:
                            remediation += (
                                f"  • {s['action']} lines {s['target_lines']} "
                                f"into {s['new_name']}()\n"
                            )
                    findings.append(
                        self._make_finding(
                            category=DebtCategory.CODE,
                            subcategory=DebtSubcategory.COMPLEXITY,
                            severity=severity,
                            title=f"High complexity: {func_name}() has CC={func_cc}",
                            description=(
                                f"Function '{func_name}()' in {file_path.name} has a "
                                f"cyclomatic complexity of {func_cc} (threshold: {th.max_per_function}). "
                                f"High complexity functions are error-prone and hard to test."
                            ),
                            file_path=str(file_path),
                            line_start=func_start,
                            line_end=func_end,
                            code_snippet=snippet,
                            suggested_changes=suggestions,
                            metrics={
                                "cyclomatic_complexity": func_cc,
                                "threshold": th.max_per_function,
                                "function_name": func_name,
                            },
                            remediation=remediation,
                            effort_hours=effort_hours_from_cyclomatic_complexity(
                                float(func_cc)
                            ),
                            rule="high-complexity",
                            symbol=func_name,
                            confidence=0.95,
                            complexity_scope=complexity_scope,
                            evidence=[
                                f"Cyclomatic complexity: {func_cc} (threshold: {th.max_per_function})",
                                f"Function: {func_name}() in {file_path.name}",
                            ],
                        )
                    )

            # Flag overall file complexity
            if complexity.get("total_complexity", 0) > th.max_per_file:
                findings.append(
                    self._make_finding(
                        category=DebtCategory.CODE,
                        subcategory=DebtSubcategory.COMPLEXITY,
                        severity=Severity.MEDIUM,
                        title=f"Complex file: {file_path.name} (total CC={complexity['total_complexity']})",
                        description=(
                            f"{file_path.name} has total cyclomatic complexity of "
                            f"{complexity['total_complexity']} (threshold: {th.max_per_file}). "
                            f"File-level complexity makes the module hard to understand end-to-end."
                        ),
                        file_path=str(file_path),
                        metrics={
                            "total_complexity": complexity["total_complexity"],
                            "max_function_complexity": max_func,
                            "avg_function_complexity": round(avg_func, 1),
                            "function_count": len(per_func),
                        },
                        remediation=(
                            "Split this file into smaller, focused modules. "
                            "Consider grouping related functions into separate files "
                            "by domain concern."
                        ),
                        effort_hours=effort_hours_from_cyclomatic_complexity(
                            float(complexity["total_complexity"])
                        ),
                        rule="complex-file",
                        complexity_scope=complexity_scope,
                        confidence=0.9,
                        evidence=[
                            f"Total CC: {complexity['total_complexity']} (threshold: {th.max_per_file})",
                            f"Max function CC: {max_func}, Avg: {round(avg_func, 1)}",
                        ],
                    )
                )

            # Nesting depth
            nesting = calculate_nesting_depth(lines, language)
            if nesting > th.nesting_depth_max:
                findings.append(
                    self._make_finding(
                        category=DebtCategory.CODE,
                        subcategory=DebtSubcategory.COMPLEXITY,
                        severity=Severity.MEDIUM,
                        title=f"Deep nesting: {file_path.name} (depth={nesting})",
                        description=(
                            f"Maximum nesting depth in {file_path.name} is {nesting} "
                            f"(threshold: {th.nesting_depth_max}). Deep nesting makes "
                            f"code hard to follow and increases cognitive load."
                        ),
                        file_path=str(file_path),
                        metrics={
                            "max_nesting_depth": nesting,
                            "threshold": th.nesting_depth_max,
                        },
                        remediation=(
                            "Reduce nesting by using early returns (guard clauses), "
                            "extracting nested blocks into well-named functions, or "
                            "using pattern matching where available."
                        ),
                        effort_hours=cap_effort_hours(nesting * 0.5),
                        rule="deep-nesting",
                        complexity_scope=complexity_scope,
                        confidence=0.95,
                        evidence=[
                            f"Nesting depth: {nesting} (threshold: {th.nesting_depth_max})",
                        ],
                    )
                )

        return findings

    @staticmethod
    def _is_test_related_file(path: Path) -> bool:
        parts = {part.lower() for part in path.parts}
        if parts.intersection({"tests", "test", "spec", "__tests__", "testing"}):
            return True

        stem = path.stem.lower()
        name = path.name.lower()
        return (
            stem.startswith("test_")
            or stem.endswith("_test")
            or stem.endswith("_spec")
            or ".test." in name
            or ".spec." in name
        )

    @staticmethod
    def _downgrade_severity(severity: Severity) -> Severity:
        if severity == Severity.CRITICAL:
            return Severity.HIGH
        if severity == Severity.HIGH:
            return Severity.MEDIUM
        return severity

    # ── Structural Issues ──────────────────────────────────────────────

    def _scan_structure(self, files: list[Path]) -> list[DebtFinding]:
        findings: list[DebtFinding] = []
        th = self.config.thresholds.size

        for file_path in files:
            lines = read_file_lines(file_path)
            if not lines:
                continue

            line_count = count_lines(lines)
            language = LanguageDetector.detect(file_path)

            # Long methods
            if language == "python":
                findings.extend(self._find_long_functions_python(file_path, lines))

            # God classes (only for class-based languages)
            if language in (
                "python",
                "java",
                "php",
                "ruby",
                "swift",
                "kotlin",
                "csharp",
                "cpp",
            ):
                findings.extend(self._find_god_classes(file_path, lines, language))

            # Long files
            if line_count["total"] > th.max_file_lines:
                findings.append(
                    self._make_finding(
                        category=DebtCategory.CODE,
                        subcategory=DebtSubcategory.STRUCTURE,
                        severity=Severity.MEDIUM,
                        title=f"Long file: {file_path.name} ({line_count['total']} lines)",
                        description=(
                            f"File exceeds {th.max_file_lines} lines. Long files are "
                            f"harder to navigate and understand."
                        ),
                        file_path=str(file_path),
                        metrics={
                            "total_lines": line_count["total"],
                            "threshold": th.max_file_lines,
                        },
                        remediation=(
                            f"Split {file_path.name} into smaller files by responsibility. "
                            f"Look for logical groupings of functions/classes."
                        ),
                        effort_hours=cap_effort_hours(line_count["total"] * 0.01),
                        rule="long-file",
                        confidence=0.95,
                        evidence=[
                            f"File lines: {line_count['total']} (threshold: {th.max_file_lines})",
                        ],
                    )
                )

        return findings

    def _find_long_functions_python(
        self, file_path: Path, lines: list[str]
    ) -> list[DebtFinding]:
        """Find Python functions that exceed the line limit."""
        findings: list[DebtFinding] = []
        th = self.config.thresholds.size

        import re

        # Simple regex-based function detection for Python
        func_pattern = re.compile(r"^\s*def\s+(\w+)\s*\(")
        class_pattern = re.compile(r"^\s*class\s+\w+")

        functions: list[dict] = []
        current_func: dict | None = None
        in_class = False

        for i, line in enumerate(lines):
            # Track class context
            if class_pattern.match(line):
                in_class = True

            if func_pattern.match(line):
                # End previous function
                if current_func:
                    current_func["end_line"] = i
                    functions.append(current_func)

                match = func_pattern.match(line)
                name = match.group(1) if match else "unknown"
                current_func = {
                    "name": name,
                    "start_line": i + 1,  # 1-indexed
                    "in_class": in_class,
                }

        # Don't forget last function
        if current_func:
            current_func["end_line"] = len(lines)
            functions.append(current_func)

        for func in functions:
            func_lines = func["end_line"] - func["start_line"] + 1
            if func_lines > th.max_function_lines:
                severity = Severity.HIGH if func_lines > 100 else Severity.MEDIUM
                findings.append(
                    self._make_finding(
                        category=DebtCategory.CODE,
                        subcategory=DebtSubcategory.STRUCTURE,
                        severity=severity,
                        title=f"Long method: {func['name']}() ({func_lines} lines)",
                        description=(
                            f"Method '{func['name']}()' in {file_path.name} is "
                            f"{func_lines} lines long (threshold: {th.max_function_lines}). "
                            f"Long methods are hard to understand, test, and reuse."
                        ),
                        file_path=str(file_path),
                        line_start=func["start_line"],
                        line_end=func["end_line"],
                        code_snippet=extract_code_snippet(
                            lines, func["start_line"], func["end_line"], max_lines=15
                        ),
                        metrics={
                            "function_lines": func_lines,
                            "threshold": th.max_function_lines,
                            "function_name": func["name"],
                        },
                        remediation=(
                            f"Extract logical blocks from {func['name']}() into smaller, "
                            f"well-named helper functions. Each function should do one thing well."
                        ),
                        effort_hours=cap_effort_hours(func_lines * 0.05),
                        rule="long-method",
                        symbol=func["name"],
                        confidence=0.95,
                        evidence=[
                            f"Method lines: {func_lines} (threshold: {th.max_function_lines})",
                        ],
                    )
                )

        return findings

    def _find_god_classes(
        self, file_path: Path, lines: list[str], language: str
    ) -> list[DebtFinding]:
        """Detect god classes — classes that are too large or have too many methods."""
        findings: list[DebtFinding] = []
        th = self.config.thresholds.size

        import re

        text = "".join(lines)
        if language in ("python",):
            class_pattern = re.compile(r"^\s*class\s+(\w+)", re.MULTILINE)
        elif language in ("java", "php", "swift", "kotlin", "csharp"):
            class_pattern = re.compile(r"^\s*(?:public\s+)?class\s+(\w+)", re.MULTILINE)
        else:
            class_pattern = re.compile(r"^\s*class\s+(\w+)", re.MULTILINE)

        classes = list(class_pattern.finditer(text))
        if not classes:
            return findings

        for i, match in enumerate(classes):
            class_name = match.group(1)
            start_pos = match.start()
            end_pos = classes[i + 1].start() if i + 1 < len(classes) else len(text)

            class_text = text[start_pos:end_pos]
            class_lines = class_text.count("\n")

            # Count methods in the class
            if language == "python":
                method_pattern = re.compile(r"^\s+def\s+(\w+)\s*\(", re.MULTILINE)
            else:
                method_pattern = re.compile(
                    r"(?:public|private|protected|static|\s)+\s+\w+\s+(\w+)\s*\(",
                    re.MULTILINE,
                )
            methods = method_pattern.findall(class_text)

            # God class check
            is_god_by_lines = class_lines > th.max_class_lines
            is_god_by_methods = len(methods) > th.max_methods_per_class

            if is_god_by_lines or is_god_by_methods:
                severity = (
                    Severity.CRITICAL
                    if class_lines > 2000
                    else Severity.HIGH
                    if class_lines > 1000
                    else Severity.MEDIUM
                )
                start_line = text[:start_pos].count("\n") + 1
                end_line = start_line + class_lines
                findings.append(
                    self._make_finding(
                        category=DebtCategory.CODE,
                        subcategory=DebtSubcategory.STRUCTURE,
                        severity=severity,
                        title=f"God class: {class_name} ({class_lines} lines, {len(methods)} methods)",
                        description=(
                            f"Class '{class_name}' has {class_lines} lines and {len(methods)} "
                            f"methods. God classes violate the Single Responsibility Principle "
                            f"and are difficult to test, understand, and modify."
                        ),
                        file_path=str(file_path),
                        line_start=start_line,
                        line_end=end_line,
                        code_snippet=extract_code_snippet(
                            lines, start_line, end_line, max_lines=15
                        ),
                        metrics={
                            "class_lines": class_lines,
                            "method_count": len(methods),
                            "threshold_lines": th.max_class_lines,
                            "threshold_methods": th.max_methods_per_class,
                            "methods": sorted(set(methods))[:30],
                        },
                        remediation=(
                            f"Split {class_name} into smaller, focused classes. "
                            f"Look for groups of methods that operate on the same data "
                            f"or implement a cohesive responsibility. Extract these into "
                            f"new classes with clear interfaces."
                        ),
                        effort_hours=cap_effort_hours(class_lines * 0.03),
                        rule="god-class",
                        symbol=class_name,
                        confidence=0.85,
                        evidence=[
                            f"Class lines: {class_lines} (threshold: {th.max_class_lines})",
                            f"Method count: {len(methods)} (threshold: {th.max_methods_per_class})",
                        ],
                    )
                )

        return findings

    # ── Code Smells ────────────────────────────────────────────────────

    def _scan_code_smells(self, files: list[Path]) -> list[DebtFinding]:
        """Detect common code smells."""
        findings: list[DebtFinding] = []
        th = self.config.thresholds.size

        for file_path in files:
            lines = read_file_lines(file_path)
            if not lines:
                continue

            language = LanguageDetector.detect(file_path)
            text = "".join(lines)

            # Count TODOs, FIXMEs, HACKs
            import re

            todo_count = len(re.findall(r"\bTODO\b", text, re.IGNORECASE))
            fixme_count = len(re.findall(r"\bFIXME\b", text, re.IGNORECASE))
            hack_count = len(re.findall(r"\bHACK\b", text, re.IGNORECASE))

            total_markers = todo_count + fixme_count + hack_count
            if total_markers >= 5:
                findings.append(
                    self._make_finding(
                        category=DebtCategory.CODE,
                        subcategory=DebtSubcategory.CODE_SMELLS,
                        severity=Severity.LOW,
                        title=f"Many TODO/FIXME markers: {file_path.name} ({total_markers} markers)",
                        description=(
                            f"{file_path.name} has {total_markers} TODO/FIXME/HACK "
                            f"markers ({todo_count} TODO, {fixme_count} FIXME, "
                            f"{hack_count} HACK). These indicate deferred work that "
                            f"may accumulate into real debt."
                        ),
                        file_path=str(file_path),
                        metrics={
                            "todo_count": todo_count,
                            "fixme_count": fixme_count,
                            "hack_count": hack_count,
                            "total_markers": total_markers,
                        },
                        remediation=(
                            "Review each TODO/FIXME marker. Either address the issue, "
                            "create a ticket, or remove stale markers."
                        ),
                        effort_hours=cap_effort_hours(total_markers * 0.5),
                        rule="many-markers",
                        confidence=0.7,
                        evidence=[
                            f"TODO: {todo_count}, FIXME: {fixme_count}, HACK: {hack_count}",
                            f"File: {file_path.name}",
                        ],
                    )
                )

            # Check for commented-out code blocks
            commented_blocks = len(
                re.findall(
                    r"(?:^\s*#.*\b(def|class|function|if|for|while|return|import)\b)",
                    text,
                    re.MULTILINE,
                )
            )
            if commented_blocks >= 3:
                findings.append(
                    self._make_finding(
                        category=DebtCategory.CODE,
                        subcategory=DebtSubcategory.CODE_SMELLS,
                        severity=Severity.LOW,
                        title=f"Commented-out code: {file_path.name} ({commented_blocks} blocks)",
                        description=(
                            f"Found {commented_blocks} commented-out code blocks in "
                            f"{file_path.name}. Commented-out code creates confusion "
                            f"and should be removed (git history preserves it)."
                        ),
                        file_path=str(file_path),
                        metrics={"commented_blocks": commented_blocks},
                        remediation=(
                            "Remove commented-out code. Use version control history "
                            "to retrieve old implementations if needed."
                        ),
                        effort_hours=0.5,
                        rule="commented-code",
                        confidence=0.6,
                        evidence=[
                            f"Commented-out code blocks: {commented_blocks}",
                            f"File: {file_path.name}",
                        ],
                    )
                )

            # Check function parameter count (Python)
            if language == "python":
                import re

                for match in re.finditer(r"def\s+(\w+)\s*\(([^)]*)\)", text):
                    func_name = match.group(1)
                    params = [p.strip() for p in match.group(2).split(",") if p.strip()]
                    actual_params = [p for p in params if p != "self" and p != "cls"]
                    if len(actual_params) > th.max_parameters_per_function:
                        findings.append(
                            self._make_finding(
                                category=DebtCategory.CODE,
                                subcategory=DebtSubcategory.CODE_SMELLS,
                                severity=Severity.MEDIUM,
                                title=f"Too many parameters: {func_name}() ({len(actual_params)} params)",
                                description=(
                                    f"Function '{func_name}()' has {len(actual_params)} "
                                    f"parameters (threshold: {th.max_parameters_per_function}). "
                                    f"Many parameters suggest the function does too much or "
                                    f"that related data should be grouped into an object."
                                ),
                                file_path=str(file_path),
                                metrics={
                                    "parameter_count": len(actual_params),
                                    "threshold": th.max_parameters_per_function,
                                    "parameters": actual_params[:15],
                                },
                                remediation=(
                                    f"Introduce a parameter object (dataclass, struct, "
                                    f"or config object) to group related parameters "
                                    f"for {func_name}()."
                                ),
                                effort_hours=1.0,
                                rule="many-params",
                                symbol=func_name,
                                confidence=0.75,
                                evidence=[
                                    f"Parameter count: {len(actual_params)} (threshold: {th.max_parameters_per_function})",
                                    f"Parameters: {', '.join(actual_params[:8])}",
                                ],
                            )
                        )

        return findings
