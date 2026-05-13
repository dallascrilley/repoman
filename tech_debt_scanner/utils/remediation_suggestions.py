"""Generate concrete remediation suggestions from code context."""

from __future__ import annotations

import re
from typing import Any


def suggest_extractions(
    lines: list[str],
    func_name: str,
    func_start: int,
    func_end: int,
    max_suggestions: int = 3,
) -> list[dict[str, Any]]:
    """Suggest concrete extractions for a complex or long function."""
    suggestions: list[dict[str, Any]] = []
    if func_start is None or func_end is None:
        return suggestions

    func_lines = lines[func_start - 1 : func_end]
    if not func_lines:
        return suggestions

    sections = _split_by_blank_lines(func_lines, func_start)
    blocks = _find_branching_blocks(func_lines, func_start)

    candidates = [s for s in sections if s["line_count"] >= 8]
    candidates += [b for b in blocks if b["line_count"] >= 6]
    candidates = _deduplicate_ranges(candidates)
    candidates.sort(key=lambda c: c["line_count"], reverse=True)

    for cand in candidates[:max_suggestions]:
        new_name = _guess_function_name(cand, func_name)
        suggestions.append(
            {
                "action": "extract",
                "target_lines": f"{cand['start_line']}-{cand['end_line']}",
                "new_name": new_name,
                "rationale": (
                    f"Extract lines {cand['start_line']}-{cand['end_line']} "
                    f"({cand['line_count']} lines, {cand.get('type', 'block')}) "
                    f"into {new_name}() to reduce {func_name}() complexity."
                ),
            }
        )

    return suggestions


def _split_by_blank_lines(
    func_lines: list[str], func_start: int
) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    current_start = 0
    current_lines: list[str] = []

    for i, line in enumerate(func_lines):
        if line.strip() == "" and current_lines:
            sections.append(
                {
                    "start_line": func_start + current_start,
                    "end_line": func_start + i - 1,
                    "line_count": len(current_lines),
                    "type": "section",
                    "preview": current_lines[0].strip()[:60],
                }
            )
            current_start = i + 1
            current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        sections.append(
            {
                "start_line": func_start + current_start,
                "end_line": func_start + len(func_lines) - 1,
                "line_count": len(current_lines),
                "type": "section",
                "preview": current_lines[0].strip()[:60],
            }
        )

    return sections


def _find_branching_blocks(
    func_lines: list[str], func_start: int
) -> list[dict[str, Any]]:
    block_pattern = re.compile(r"^\s+(if\s+|for\s+|while\s+|try\s*:|with\s+)")
    blocks: list[dict[str, Any]] = []

    i = 0
    while i < len(func_lines):
        line = func_lines[i]
        match = block_pattern.match(line)
        if match:
            block_type = match.group(1).strip().rstrip(":")
            start = i
            base_indent = len(line) - len(line.lstrip())
            j = i + 1
            while j < len(func_lines):
                next_line = func_lines[j]
                if next_line.strip() == "":
                    j += 1
                    continue
                next_indent = len(next_line) - len(next_line.lstrip())
                if next_indent <= base_indent and not next_line.strip().startswith(
                    ("elif", "else", "except", "finally", "else:")
                ):
                    break
                j += 1
            end = j - 1
            line_count = end - start + 1
            if line_count >= 4:
                blocks.append(
                    {
                        "start_line": func_start + start,
                        "end_line": func_start + end,
                        "line_count": line_count,
                        "type": f"{block_type}-block",
                        "preview": line.strip()[:60],
                    }
                )
            i = j
        else:
            i += 1

    return blocks


def _deduplicate_ranges(
    candidates: list[dict[str, Any]], overlap_threshold: float = 0.5
) -> list[dict[str, Any]]:
    if not candidates:
        return candidates

    sorted_cands = sorted(candidates, key=lambda c: c["start_line"])
    result: list[dict[str, Any]] = []

    for cand in sorted_cands:
        overlaps = False
        for kept in result:
            overlap_start = max(cand["start_line"], kept["start_line"])
            overlap_end = min(cand["end_line"], kept["end_line"])
            if overlap_end >= overlap_start:
                overlap_len = overlap_end - overlap_start + 1
                min_len = min(cand["line_count"], kept["line_count"])
                if overlap_len / min_len >= overlap_threshold:
                    overlaps = True
                    break
        if not overlaps:
            result.append(cand)

    return result


def _guess_function_name(candidate: dict[str, Any], parent_name: str) -> str:
    preview = candidate.get("preview", "").lower()
    block_type = candidate.get("type", "")

    keywords = {
        "parser": "_build_parser",
        "argparse": "_build_parser",
        "config": "_load_config",
        "output": "_build_output",
        "report": "_generate_report",
        "format": "_format_output",
        "scan": "_run_scan",
        "baseline": "_handle_baseline",
        "suppress": "_handle_suppressions",
        "diff": "_run_diff",
        "explain": "_explain_finding",
        "precommit": "_run_precommit",
        "history": "_load_history",
        "test": "_run_tests",
        "validate": "_validate_input",
        "parse": "_parse_input",
        "render": "_render_output",
        "write": "_write_output",
        "read": "_read_input",
        "load": "_load_data",
        "save": "_save_data",
        "fetch": "_fetch_data",
        "filter": "_apply_filters",
        "sort": "_sort_results",
        "merge": "_merge_results",
        "transform": "_transform_data",
        "check": "_check_condition",
        "setup": "_setup_environment",
        "cleanup": "_cleanup",
        "process": "_process_data",
        "handle": "_handle_event",
        "route": "_route_request",
        "schedule": "_schedule_task",
        "execute": "_execute_task",
        "run": "_run_task",
        "compute": "_compute_value",
        "analyze": "_analyze_data",
        "log": "_log_event",
        "monitor": "_monitor_state",
        "error": "_handle_error",
        "retry": "_retry_operation",
        "cache": "_cache_result",
        "store": "_store_data",
        "serialize": "_serialize_data",
        "verify": "_verify_data",
        "authenticate": "_authenticate",
        "login": "_authenticate",
        "create": "_create_resource",
        "update": "_update_resource",
        "delete": "_delete_resource",
        "search": "_search_resources",
        "sync": "_sync_data",
        "open": "_open_resource",
        "close": "_close_resource",
        "connect": "_connect_resource",
        "select": "_select_items",
        "limit": "_limit_items",
        "clean": "_clean_items",
        "normalize": "_normalize_items",
        "optimize": "_optimize_items",
        "tune": "_tune_items",
        "balance": "_balance_items",
        "assign": "_assign_items",
        "tag": "_tag_items",
        "flag": "_flag_items",
        "plan": "_plan_items",
        "design": "_design_items",
        "build": "_build_items",
        "generate": "_generate_items",
        "make": "_make_items",
        "shape": "_shape_items",
        "break": "_break_items",
    }

    for keyword, name in keywords.items():
        if keyword in preview:
            return name

    if "for-loop" in block_type or "while-loop" in block_type:
        return f"_process_{parent_name.lstrip('_')}"
    if "if-block" in block_type or "try-block" in block_type:
        return f"_handle_{parent_name.lstrip('_')}"
    if "with-block" in block_type:
        return f"_manage_{parent_name.lstrip('_')}"

    return f"_extract_{parent_name.lstrip('_')}_{candidate['start_line']}"
