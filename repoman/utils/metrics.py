"""Code metrics calculation utilities — complexity, duplication, scoring."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from repoman.utils.file_utils import (
    LanguageDetector,
    read_file_lines,
    strip_comments,
)


def calculate_cyclomatic_complexity(lines: list[str], language: str) -> dict[str, Any]:
    """Calculate cyclomatic complexity metrics for a file.

    Counts branching keywords relevant to the detected language.
    Returns total complexity and per-function/per-file metrics.
    """
    text = "".join(lines)

    # Branching keywords across languages (simplified but effective)
    branch_patterns = [
        r"\bif\b",
        r"\belse\s+if\b",
        r"\bfor\b",
        r"\bwhile\b",
        r"\bcase\b",
        r"\bcatch\b",
        r"\bexcept\b",
        r"\band\b(?!\s*\n)",  # logical and
        r"\bor\b(?!\s*\n)",  # logical or
        r"\?\s*[^:]+\s*:",  # ternary
        r"\bwhen\b",  # Kotlin when
        r"\bmatch\b",  # Rust match
        r"\bswitch\b",
    ]

    total_branches = 0
    for pattern in branch_patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        total_branches += len(matches)

    # Cyclomatic complexity = 1 + number of branches
    complexity = 1 + total_branches

    # Estimate per-function complexity
    functions = _extract_functions(lines, language)
    func_complexities = {}
    func_line_ranges = {}
    for func_name, func_info in functions.items():
        func_text = "".join(func_info["lines"])
        func_branches = sum(
            len(re.findall(p, func_text, re.IGNORECASE)) for p in branch_patterns
        )
        func_complexities[func_name] = 1 + func_branches
        func_line_ranges[func_name] = {
            "start_line": func_info["start_line"],
            "end_line": func_info["end_line"],
        }

    return {
        "total_complexity": complexity,
        "per_function": func_complexities,
        "per_function_lines": func_line_ranges,
        "max_function_complexity": (
            max(func_complexities.values()) if func_complexities else 0
        ),
        "avg_function_complexity": (
            sum(func_complexities.values()) / len(func_complexities)
            if func_complexities
            else 0
        ),
    }


def count_lines(file_path: Path | list[str]) -> dict[str, int]:
    """Count various line metrics for a file.

    Returns total, code, comment, and blank line counts.
    """
    if isinstance(file_path, Path):
        lines = read_file_lines(file_path)
    else:
        lines = file_path

    total = len(lines)
    blank = sum(1 for line in lines if line.strip() == "")
    code = total - blank

    # Estimate comments (naive but useful)
    comment_lines = 0
    for line in lines:
        stripped = line.strip()
        if (
            stripped.startswith("#")
            or stripped.startswith("//")
            or stripped.startswith("--")
        ):
            comment_lines += 1
        elif (
            stripped.startswith("/*")
            or stripped.startswith('"""')
            or stripped.startswith("'''")
        ):
            comment_lines += 1

    return {
        "total": total,
        "code": code,
        "comment": comment_lines,
        "blank": blank,
        "comment_ratio": round(comment_lines / max(total, 1), 2),
    }


def detect_duplicates(
    files: list[Path],
    min_block_lines: int = 6,
    similarity_threshold: float = 0.85,
) -> list[dict[str, Any]]:
    """Detect duplicate code blocks across files.

    Uses a normalized-line hashing approach:
    1. Strip comments and normalize whitespace
    2. Hash consecutive lines
    3. Find matching hash sequences across files

    Returns a list of duplicate blocks with file locations.
    """
    if len(files) < 2:
        return []

    # Collect normalized lines per file
    file_lines: dict[Path, list[str]] = {}
    for fp in files:
        lang = LanguageDetector.detect(fp)
        raw = read_file_lines(fp)
        no_comments = strip_comments(raw, lang)
        # Normalize: strip whitespace, convert to lowercase
        normalized = [re.sub(r"\s+", " ", line).strip().lower() for line in no_comments]
        file_lines[fp] = normalized

    # Build a hash index: hash -> [(file, line_number)]
    hash_index: dict[str, list[tuple[Path, int]]] = defaultdict(list)
    for fp, lines in file_lines.items():
        for i, line in enumerate(lines):
            if len(line) > 10:  # Ignore very short lines
                h = hashlib.md5(line.encode()).hexdigest()[:16]
                hash_index[h].append((fp, i + 1))  # 1-indexed

    # Find sequences of matching lines
    duplicates: list[dict[str, Any]] = []
    seen_blocks: set[tuple] = set()

    for fp, lines in file_lines.items():
        i = 0
        while i < len(lines) - min_block_lines:
            seq_hashes = []
            for j in range(i, min(i + min_block_lines, len(lines))):
                line = lines[j]
                if len(line) > 10:
                    seq_hashes.append(hashlib.md5(line.encode()).hexdigest()[:16])
                else:
                    seq_hashes.append("")

            # Find other files with the same starting hash
            if seq_hashes[0] and seq_hashes[0] in hash_index:
                candidates = [(f, ln) for f, ln in hash_index[seq_hashes[0]] if f != fp]
                for other_file, other_line in candidates:
                    if other_line >= len(file_lines[other_file]):
                        continue
                    # Extend the match
                    match_len = 1
                    for k in range(1, min_block_lines):
                        oi = other_line + k - 1
                        if (
                            oi < len(file_lines[other_file])
                            and k < len(seq_hashes)
                            and lines[i + k] == file_lines[other_file][oi]
                        ):
                            match_len += 1
                        else:
                            break

                    if match_len >= min_block_lines:
                        # Check similarity
                        similarity = match_len / max(min_block_lines, match_len)
                        if similarity >= similarity_threshold:
                            block_id = tuple(
                                sorted(
                                    [(str(fp), i + 1), (str(other_file), other_line)]
                                )
                            )
                            if block_id not in seen_blocks:
                                seen_blocks.add(block_id)
                                duplicates.append(
                                    {
                                        "file_a": str(fp),
                                        "line_a": i + 1,
                                        "file_b": str(other_file),
                                        "line_b": other_line,
                                        "lines": match_len,
                                        "similarity": round(similarity, 2),
                                    }
                                )
            i += 1

    # Deduplicate and limit results
    return duplicates[:200]


def _extract_functions(lines: list[str], language: str) -> dict[str, dict[str, Any]]:
    """Extract function/method bodies from source lines.

    Uses regex patterns specific to each language.
    Returns a dict mapping function name to:
      - lines: list of source lines
      - start_line: 1-based start line number
      - end_line: 1-based end line number (inclusive)
    """
    text = "".join(lines)

    # Function definition patterns by language
    patterns = {
        "python": r"def\s+(\w+)\s*\(",
        "javascript": r"function\s+(\w+)\s*\(|(\w+)\s*=\s*(?:async\s+)?function\s*\(|(\w+)\s*=\s*\([^)]*\)\s*=>",
        "typescript": r"function\s+(\w+)\s*\(|(\w+)\s*=\s*(?:async\s+)?function\s*\(|(\w+)\s*=\s*\([^)]*\)\s*=>",
        "java": r"(?:public|private|protected|static|\s)+\s+(\w+)\s+(\w+)\s*\(",
        "ruby": r"def\s+(\w+)",
        "go": r"func\s+(?:\(\w+\s+\*?\w+\)\s+)?(\w+)\s*\(",
        "rust": r"fn\s+(\w+)\s*\(",
        "php": r"function\s+(\w+)\s*\(",
        "swift": r"func\s+(\w+)\s*\(",
        "kotlin": r"fun\s+(\w+)\s*\(",
    }

    func_pattern = patterns.get(language, r"(?:def|function|func|fn)\s+(\w+)\s*\(")
    functions: dict[str, dict[str, Any]] = {}

    for match in re.finditer(func_pattern, text, re.MULTILINE):
        name = match.group(1) or match.group(2) or match.group(3)
        if not name:
            continue
        # Compute line numbers from character positions
        start_char = match.start()
        start_line = text[:start_char].count("\n") + 1
        # Extract the function body (from match start to next function or end)
        # Find the next function definition
        next_match = None
        for nm in re.finditer(func_pattern, text[start_char + 1 :], re.MULTILINE):
            next_match = nm
            break
        body_end_char = start_char + 1 + next_match.start() if next_match else len(text)
        end_line = text[:body_end_char].count("\n") + 1
        func_text = text[start_char:body_end_char]
        functions[name] = {
            "lines": func_text.splitlines(keepends=True),
            "start_line": start_line,
            "end_line": end_line,
        }

    return functions


def calculate_nesting_depth(lines: list[str], language: str) -> int:
    """Estimate maximum control-flow nesting depth for a source file.

    This intentionally ignores presentation/layout indentation such as nested
    JSX/TSX markup. For Python it tracks indentation only for real control-flow
    blocks. For brace-oriented languages it tracks braces opened by control-flow
    constructs rather than all braces.
    """
    no_comments = strip_comments(lines, language)

    if language == "python":
        return _calculate_python_nesting_depth(no_comments)

    if language == "ruby":
        return _calculate_ruby_nesting_depth(no_comments)

    if language in {
        "javascript",
        "typescript",
        "java",
        "go",
        "rust",
        "php",
        "swift",
        "kotlin",
        "csharp",
        "cpp",
        "c",
    }:
        return _calculate_brace_nesting_depth(no_comments, language)

    return 0


def _calculate_python_nesting_depth(lines: list[str]) -> int:
    """Track nesting only for Python control-flow blocks."""
    control_pattern = re.compile(
        r"^(if|elif|else|for|while|try|except|finally|with|match)\b"
    )
    block_stack: list[int] = []
    max_depth = 0

    for raw_line in lines:
        line = raw_line.rstrip("\n")
        stripped = line.strip()
        if not stripped:
            continue

        indent = len(line) - len(line.lstrip(" \t"))
        while block_stack and indent <= block_stack[-1]:
            block_stack.pop()

        if stripped.endswith(":") and control_pattern.match(stripped):
            block_stack.append(indent)
            max_depth = max(max_depth, len(block_stack))

    return max_depth


def _strip_ruby_block_comments(lines: list[str]) -> list[str]:
    """Remove =begin/=end Ruby block comment regions."""
    result = []
    in_block = False
    for line in lines:
        stripped = line.strip()
        if stripped == "=begin":
            in_block = True
            continue
        if stripped == "=end" and in_block:
            in_block = False
            continue
        if not in_block:
            result.append(line)
    return result


def _calculate_ruby_nesting_depth(lines: list[str]) -> int:
    """Track nesting for Ruby control-flow blocks and ``do`` iterators."""
    control_start_pattern = re.compile(
        r"^(if|unless|elsif|else|for|while|until|case|when|begin|rescue|ensure)\b"
    )
    do_block_pattern = re.compile(r"\b(do)\b")
    end_pattern = re.compile(r"^end\b")

    depth = 0
    max_depth = 0

    for raw_line in _strip_ruby_block_comments(lines):
        stripped = raw_line.strip()
        if not stripped:
            continue

        if end_pattern.match(stripped):
            depth = max(depth - 1, 0)
            continue

        starts_block = control_start_pattern.match(stripped) or do_block_pattern.search(
            stripped
        )
        if starts_block:
            depth += 1
            max_depth = max(max_depth, depth)

    return max_depth


def _calculate_brace_nesting_depth(lines: list[str], language: str) -> int:
    """Track braces opened by control-flow statements only."""
    # 'case' is a label inside switch, not an independent block opener — excluded
    control_pattern = re.compile(
        r"\b(if|else\s+if|else|for|while|switch|catch|try|do|when)\b"
    )
    # JSX text can hold prose such as "for now, while busy", so in JS and TS only
    # a line that reads as a control statement can own a `{` on the next line,
    # and that brace must not hug an expression the way `{items.map(...)}` does.
    may_hold_jsx = language in {"javascript", "typescript"}
    allman_pattern = re.compile(
        r"^(?:\}\s*)?(?:(?:(?:else\s+)?if|for|while|switch|catch|when)\b[^(]*\(.*\)"
        r"|else|try|do)$"
    )
    # A Rust `'` also starts a lifetime, so only match it as a char literal.
    single_quoted = (
        r"'(?:\\[^']+|[^'\\])'" if language == "rust" else r"'(?:\\.|[^'\\])*'"
    )
    string_pattern = re.compile(
        rf""""(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`|(?:\bb|(?<!\w)){single_quoted}"""
    )
    # A brace in a JS regex such as `/{/g` would otherwise never be closed.
    regex_literal = re.compile(
        r"(?:(?<=[(=,:!&|?\[])|\breturn\b)\s*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\\[])+/"
    )
    open_braces: list[bool] = []  # True where the brace opened a control block
    depth = 0
    max_depth = 0
    carry_pending = 0

    for raw_line in lines:
        line = string_pattern.sub('""', raw_line.strip())
        if may_hold_jsx:
            line = regex_literal.sub('""', line)
        if not line:
            continue

        same_line_controls = len(control_pattern.findall(line))
        pending_blocks = same_line_controls if "{" in line else 0
        if re.match(r"\{(?:[\s}]|$)" if may_hold_jsx else r"\{", line):
            # Allman style: only a line that opens with `{` can be the block of
            # a control statement on the previous line. Any other brace there
            # is an object literal or JSX expression.
            pending_blocks += carry_pending
        carry_pending = 0
        for char in line:
            if char == "{":
                is_block = pending_blocks > 0
                open_braces.append(is_block)
                if is_block:
                    depth += 1
                    pending_blocks -= 1
                    max_depth = max(max_depth, depth)
            elif char == "}" and open_braces:
                if open_braces.pop():
                    depth -= 1

        if (
            allman_pattern.match(line)
            if may_hold_jsx
            else "{" not in line and ";" not in line
        ):
            carry_pending = same_line_controls

    return max_depth


def calculate_debt_score(
    findings: list[Any],
    total_files: int,
    total_lines: int,
) -> dict[str, Any]:
    """Calculate an overall debt score (1000 = clean, 0 = maximum debt).

    Scoring model:
    - Start at 1000
    - Deduct per finding: severity_weight × category_multiplier
    - Normalize by project size
    - Cap at 0 minimum
    """
    import math

    if isinstance(findings, list) and findings and hasattr(findings[0], "severity"):
        # findings are DebtFinding objects
        deductions = sum(f.severity.weight for f in findings)
    else:
        deductions = sum(f.get("severity_weight", 20) for f in findings)

    # Normalize by project size
    size_factor = math.log(max(total_lines, 1000)) / math.log(1000)
    normalized_deduction = deductions / size_factor

    # Cap deduction at 1000
    score = max(0, 1000 - int(normalized_deduction))

    # Category breakdown
    categories: dict[str, int] = {}
    for finding in findings:
        cat = (
            finding.category.value
            if hasattr(finding, "category")
            else finding.get("category", "unknown")
        )
        if cat not in categories:
            categories[cat] = 0
        sev = (
            finding.severity.value
            if hasattr(finding, "severity")
            else finding.get("severity", "low")
        )
        weights = {"critical": 100, "high": 50, "medium": 20, "low": 5}
        categories[cat] += weights.get(sev, 5)

    return {
        "score": score,
        "categories": categories,
        "deduction": int(normalized_deduction),
        "files_scanned": total_files,
        "lines_scanned": total_lines,
    }


# --- Single-finding remediation effort (capped for trust / ROI) ----------------

_DEFAULT_FINDING_EFFORT_CAP = 20.0


def effort_hours_from_cyclomatic_complexity(
    cc: float, *, cap_total: float = _DEFAULT_FINDING_EFFORT_CAP
) -> float:
    """Diminishing-returns hours from cyclomatic complexity.

    ``min(CC, 20) * 0.5 + max(0, CC - 20) * 0.1`` then capped (e.g. CC=56 → 13.6h).
    """

    cc = max(0.0, float(cc))
    raw = min(cc, 20.0) * 0.5 + max(0.0, cc - 20.0) * 0.1
    return round(min(raw, cap_total), 1)


def effort_hours_from_duplicated_lines(
    lines_dup: float, *, cap_total: float = _DEFAULT_FINDING_EFFORT_CAP
) -> float:
    """``(duplicate_lines / 10) * 0.5`` capped."""

    raw = (max(0.0, float(lines_dup)) / 10.0) * 0.5
    return round(min(raw, cap_total), 1)


def cap_effort_hours(
    raw: float, *, cap_total: float = _DEFAULT_FINDING_EFFORT_CAP
) -> float:
    """Clamp any raw hour estimate for one finding."""

    return round(min(max(float(raw), 0.0), cap_total), 1)
