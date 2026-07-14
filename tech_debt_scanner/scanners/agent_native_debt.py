"""Agent-Native Debt Scanner — detects code hostile to AI agent workflows.

Checks for patterns that make software usable by humans but hostile to agents:
missing action/context parity, isolated workspaces, poor tool primitives,
hidden capabilities, no resumability, and no agent-native tests.

Category: agent_native (td-56c5e2)

─── Agent-Native Debt Rule Pack ──────────────────────────────────────
Why this matters:
  Software that is "usable by humans" often fails AI agents silently.
  Agents need different affordances: structured output, composable
  primitives, shared workspaces, completion signals, and agent-native
  documentation.  This scanner surfaces those gaps.

Subcategories & Rules:
  action_parity        action-parity-gap     % of actions agents can perform
  context_parity       missing-agent-context  No AGENTS.md / CLAUDE.md
                       missing-env-example    .env exists but no .env.example
                       swallowed-errors       Bare except/pass silencing errors
                       magic-values           Hardcoded URLs/paths/ports
  shared_workspace     isolated-agent-output  Agent-only output directories
                       hardcoded-tmp-paths    /tmp paths without config
                       agent-only-data-store  Agent-specific state/data dirs
  tool_design          workflow-tools         Bundled operations vs primitives
                       crud-gaps              Missing Update/Delete operations
                       static-constraints     Hardcoded lists/enums
                       hidden-capabilities    Public functions sans docstrings
  capability_discovery undiscoverable-actions Actions without docs or --help
  agent_execution      void-functions         No return/output/exception raise
                       missing-idempotency    CLI without --force/skip flags
                       no-checkpoint          Long functions sans save/state
  prompt_native        missing-agent-instructions  No .cursorrules or equivalent
                       missing-readme              No README for setup context
                       missing-contributing        No contributing guide
  agent_testing        untested-agent-surfaces     CLI/API files without tests
                       no-test-directory           No tests/ directory at all

Severity mapping:
  CRITICAL  gap_pct > 60%  (action parity only)
  HIGH      >10 swallows, >20 hidden, >15 void, >5 untested, no README
  MEDIUM    4-10 swallows, 10-20 hidden, 5-15 void, isolated dirs found
  LOW       <4 swallows, <10 hidden, <5 void, magic values, static constraints

Configuration:
  scanners.agent_native_debt.enabled: true  (config.yaml / ScannerConfig)
  All checks run by default. Disable via config toggle to suppress
  the entire agent-native debt category.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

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

# ── Action detection patterns ─────────────────────────────────────────
# Regex patterns that identify user-facing actions in source code.
# Each pattern captures the action name and location.

_ACTION_PATTERNS: dict[str, list[tuple[str, str]]] = {
    # Language -> [(pattern, description)]
    "python": [
        # Flask / FastAPI / Django REST routes
        (
            r"@\w+\.(?:route|get|post|put|delete|patch|head|options)\s*\(['\"]([^'\"]+)['\"]",
            "HTTP route",
        ),
        # FastAPI router decorators
        (
            r"@router\.(?:get|post|put|delete|patch)\s*\(['\"]([^'\"]+)['\"]",
            "FastAPI route",
        ),
        # argparse subcommands / CLI entry points
        (r"\.add_parser\s*\(['\"]([^'\"]+)['\"]", "CLI subcommand"),
        # click / typer commands
        (
            r"@(?:click|app)\.command\s*\(['\"]?([^'\")]+)['\"]?\)",
            "CLI command (click/typer)",
        ),
        # @cli.command decorator
        (r"@cli\.command\s*\(['\"]?([^'\")]+)['\"]?\)", "CLI command (group)"),
        # console_scripts entry points in setup.cfg/pyproject
        (r"^(\w[\w-]+)\s*=\s*[\w.]+:main", "Console script entry point"),
        # def main() at module level — potential CLI
        (r"^def\s+(main|run)\s*\(([^)]*)\)(?:\s*->\s*\S+)?\s*:", "Module entry point"),
        # Public API functions (top-level def with __all__ or exports)
        (r"^def\s+(\w+)\s*\(([^)]*)\)(?:\s*->\s*\S+)?\s*:", "Public function"),
    ],
    "javascript": [
        (
            r"app\.(?:get|post|put|delete|patch|use)\s*\(['\"]([^'\"]+)['\"]",
            "Express route",
        ),
        (
            r"router\.(?:get|post|put|delete|patch)\s*\(['\"]([^'\"]+)['\"]",
            "Express router",
        ),
        (r"exports\.(\w+)\s*=", "Module export"),
    ],
    "typescript": [
        (r"@(?:Get|Post|Put|Delete|Patch)\s*\(['\"]([^'\"]+)['\"]\)", "NestJS route"),
        (
            r"app\.(?:get|post|put|delete|patch|use)\s*\(['\"]([^'\"]+)['\"]",
            "Express route",
        ),
    ],
    "go": [
        (r"\.HandleFunc\s*\(['\"]([^'\"]+)['\"]", "Go HTTP handler"),
        (r"\.GET\s*\(['\"]([^'\"]+)['\"]", "Gin route"),
    ],
    "rust": [
        (
            r"#\[(?:get|post|put|delete|patch)\s*\(['\"]([^'\"]+)['\"]\)\]",
            "Actix route",
        ),
    ],
}

# Agent accessibility signals — patterns that indicate agent-friendliness
_AGENT_SIGNALS: dict[str, list[str]] = {
    "python": [
        r"--help",  # CLI help flag
        r"--json",  # Structured JSON output
        r"--format",  # Output format option
        r"json\.dumps?",  # JSON output
        r"rich",  # Rich terminal output (agent-parseable)
        r"v1:",  # Versioned output (fingerprint-like)
    ],
    "javascript": [
        r"--help",
        r"--json",
        r"JSON\.stringify",
    ],
    "typescript": [
        r"--help",
        r"--json",
        r"JSON\.stringify",
    ],
}

# Agent documentation signals per language
_DOC_SIGNALS: dict[str, list[str]] = {
    "python": [
        r'"""',  # Triple-quote docstring
        r":param",  # Sphinx-style param docs
        r":return",  # Sphinx-style return docs
        r":raises",  # Error documentation
    ],
}


def _find_actions(
    lines: list[str], language: str, file_path: Path
) -> list[dict[str, Any]]:
    """Detect user-facing actions in source lines.

    Returns a list of action dicts with keys:
        action_name, action_type, file_path, line_number,
        has_docstring, has_type_hints, has_help_flag, has_json_output.
    """
    actions: list[dict[str, Any]] = []
    text = "".join(lines)
    patterns = _ACTION_PATTERNS.get(language, [])

    for pattern, action_type in patterns:
        for match in re.finditer(pattern, text, re.MULTILINE):
            name = match.group(1)
            line_no = text[: match.start()].count("\n") + 1

            # Deduplicate by (name, type, line) — same action detected by
            # multiple patterns is fine (they differ in type specificity)
            actions.append(
                {
                    "action_name": name,
                    "action_type": action_type,
                    "file_path": str(file_path),
                    "line_number": line_no,
                }
            )

    return actions


def _check_agent_accessibility(
    lines: list[str], language: str, action: dict[str, Any]
) -> dict[str, Any]:
    """Check whether an action has agent-accessible equivalents.

    Returns a dict with accessibility signals.
    """
    text = "".join(lines)
    func_name = action["action_name"]

    # Check docstring proximity
    has_docstring = False
    doc_signals = _DOC_SIGNALS.get(language, [r'"""'])
    # Look for docstring within 10 lines after the function definition
    start_line = max(0, action["line_number"] - 1)
    window = "".join(lines[start_line : start_line + 15])
    for sig in doc_signals:
        if sig in window:
            has_docstring = True
            break

    # Check type hints (Python-specific)
    has_type_hints = False
    if language == "python":
        # Look at the function signature for type annotations
        func_pattern = rf"def\s+{re.escape(func_name)}\s*\(([^)]*)\)"
        func_match = re.search(func_pattern, text)
        if func_match:
            params = func_match.group(1)
            has_type_hints = (
                ":" in params
                or "->"
                in text[func_match.start() : func_match.start() + 500].split("\n")[0]
            )

    # Check for help/json flags in the file
    has_help_flag = any(
        re.search(sig, text, re.IGNORECASE) for sig in [r"--help", r"-h\b"]
    )
    has_json_output = any(
        re.search(sig, text, re.IGNORECASE)
        for sig in [r"--json", r"--format\s+json", r"json\.dumps?", r"JSON\.stringify"]
    )

    # Agent-accessible if at least 2 signals present
    signals = sum([has_docstring, has_type_hints, has_help_flag, has_json_output])
    is_agent_accessible = signals >= 2

    return {
        "has_docstring": has_docstring,
        "has_type_hints": has_type_hints,
        "has_help_flag": has_help_flag,
        "has_json_output": has_json_output,
        "agent_signals": signals,
        "is_agent_accessible": is_agent_accessible,
    }


def _count_swallowed_go_errors(text: str) -> int:
    """Count only Go error branches that appear to ignore the error value.

    We intentionally avoid flagging every `if err != nil { ... }` branch because
    many such blocks properly handle/propagate errors. This scanner should only
    count likely-swallowed branches such as empty blocks or explicit `_ = err`.

    Limitation: matching uses a regex that ends each branch at the first ``}``,
    so some nested-brace shapes can be misclassified; treat counts as heuristic.
    """
    count = 0
    pattern = re.compile(
        r"if\s+(?:[^;{}]+;\s*)?err\s*!=\s*nil\s*\{(?P<body>[^}]*)\}",
        re.MULTILINE | re.DOTALL,
    )
    for match in pattern.finditer(text):
        body = match.group("body").strip()
        if not body:
            count += 1
            continue

        body_wo_comments = re.sub(r"//.*", "", body).strip()
        if not body_wo_comments:
            count += 1
            continue

        if re.search(r"\b_\s*=\s*err\b", body_wo_comments):
            count += 1

    return count


class AgentNativeDebtScanner(BaseScanner):
    """Scans for agent-native debt: patterns that make software hostile to AI agents.

    Subcategories:
        action_parity       — Agents can't perform every action a human can
        context_parity      — Agents lack context that humans get
        shared_workspace    — Agents can't work in the same workspace
        tool_design         — Poor tool primitives for agent use
        capability_discovery — Agents can't discover available actions
        agent_execution     — No resumability, idempotency, or error recovery
        prompt_native       — Missing AGENTS.md, poor context docs
        agent_testing       — No tests for agent workflows
    """

    name = "agent_native_debt"
    category = "agent_native"
    _MOBILE_PACK_IDS = {"mobile", "ios", "android", "react-native", "expo"}

    def scan(self, files: list[Path]) -> list[DebtFinding]:
        findings: list[DebtFinding] = []

        # 1. Action parity — can agents perform all human actions?
        findings.extend(self._scan_action_parity(files))

        # 2. Context parity — do agents get the same context as humans?
        findings.extend(self._scan_context_parity(files))

        # 3. Shared workspace — can agents work in the same environment?
        findings.extend(self._scan_shared_workspace(files))

        # 4. Tool design — are tools designed for agent use?
        findings.extend(self._scan_tool_design(files))

        # 5. Capability discovery — can agents discover what they can do?
        findings.extend(self._scan_capability_discovery(files))

        # 6. Agent execution — resumability, idempotency, error recovery
        findings.extend(self._scan_agent_execution(files))

        # 7. Prompt-native — AGENTS.md, context docs, inline guidance
        findings.extend(self._scan_prompt_native(files))

        # 8. Agent testing — tests for agent workflows
        findings.extend(self._scan_agent_testing(files))

        # 9. Optional mobile checks — only for explicitly enabled mobile packs
        findings.extend(self._scan_mobile_checks(files))

        return findings

    # ── Action Parity ──────────────────────────────────────────────────

    def _scan_action_parity(self, files: list[Path]) -> list[DebtFinding]:
        """Detect gaps where agents cannot perform actions a human can.

        Builds a capability map: for every detected user-facing action,
        checks whether an agent-accessible equivalent exists (CLI, SDK,
        structured output, documentation). Emits a summary finding with
        parity score and individual gap findings for uncovered actions.
        """
        findings: list[DebtFinding] = []
        source_files = [
            f for f in files if f.suffix in (".py", ".js", ".ts", ".go", ".rs")
        ]

        # Collect all actions and their accessibility
        all_actions: list[dict[str, Any]] = []
        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            language = LanguageDetector.detect(fp)
            actions = _find_actions(lines, language, fp)
            for action in actions:
                access = _check_agent_accessibility(lines, language, action)
                action.update(access)
                all_actions.append(action)

        if not all_actions:
            return findings

        # Compute parity score
        accessible = [a for a in all_actions if a["is_agent_accessible"]]
        accessible_count = len(accessible)
        total = len(all_actions)
        gap_count = total - accessible_count
        parity_pct = round(accessible_count / max(total, 1) * 100, 1)

        # Build the capability map
        capability_map = []
        for a in all_actions:
            capability_map.append(
                {
                    "action_name": a["action_name"],
                    "action_type": a["action_type"],
                    "location": f"{a['file_path']}:{a['line_number']}",
                    "agent_tool": (
                        "CLI/SDK available"
                        if a["is_agent_accessible"]
                        else "None detected"
                    ),
                    "prompt_ref": (
                        a["file_path"] if a["has_docstring"] else "No doc reference"
                    ),
                    "signals": {
                        "docstring": a["has_docstring"],
                        "type_hints": a["has_type_hints"],
                        "help_flag": a["has_help_flag"],
                        "json_output": a["has_json_output"],
                    },
                    "status": "accessible" if a["is_agent_accessible"] else "gap",
                }
            )

        # Severity based on parity gap
        gap_pct = 100 - parity_pct
        severity = (
            Severity.CRITICAL
            if gap_pct > 60
            else (
                Severity.HIGH
                if gap_pct > 30
                else Severity.MEDIUM
                if gap_pct > 15
                else Severity.LOW
            )
        )

        # Emit summary finding
        findings.append(
            self._make_finding(
                rule="action-parity-gap",
                category=DebtCategory.AGENT_NATIVE,
                subcategory=DebtSubcategory.ACTION_PARITY,
                severity=severity,
                title=f"Action parity: {accessible_count}/{total} actions agent-accessible ({parity_pct}%)",
                description=(
                    f"Out of {total} detected user-facing actions, {accessible_count} have "
                    f"agent-accessible equivalents (CLI, SDK, structured output, or docs). "
                    f"{gap_count} actions are only accessible through the UI "
                    f"with no known agent pathway."
                ),
                metrics={
                    "total_actions": total,
                    "accessible_actions": accessible_count,
                    "parity_pct": parity_pct,
                    "gap_count": gap_count,
                    "capability_map": capability_map,
                    "gap_actions": [
                        a["action_name"]
                        for a in all_actions
                        if not a["is_agent_accessible"]
                    ][:20],
                },
                remediation=(
                    "For each gap, add at least one agent-accessible equivalent: "
                    "a CLI command, a documented API endpoint with structured output, "
                    "or a prompt-friendly wrapper with --help and --json flags."
                ),
                effort_hours=cap_effort_hours(gap_count * 2.0),
                confidence=0.75,
                evidence=[
                    "Parity % based on action accessibility signals (docstring, type hints, help, JSON output)"
                ],
            )
        )

        return findings

    # ── Context Parity ─────────────────────────────────────────────────

    def _scan_context_parity(self, files: list[Path]) -> list[DebtFinding]:
        """Detect gaps where agents lack context that humans get.

        Checks for:
        - Missing agent context files (AGENTS.md, CLAUDE.md)
        - Missing .env.example (agents can't discover env vars)
        - Swallowed errors (agents can't see failures)
        - Undocumented magic values (agents can't infer intent)
        - Files with no inline context (no comments/docstrings)
        """
        findings: list[DebtFinding] = []
        root = self.config.project_root

        # ── 1. Agent context file ──────────────────────────────────
        agent_context_files = [
            "AGENTS.md",
            "CLAUDE.md",
            "AGENTS.txt",
            "CLAUDE.txt",
            ".cursorrules",
            ".github/copilot-instructions.md",
        ]
        has_agent_context = any((root / f).exists() for f in agent_context_files)

        if not has_agent_context:
            findings.append(
                self._make_finding(
                    rule="missing-agent-context",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.CONTEXT_PARITY,
                    severity=Severity.HIGH,
                    title="Missing agent context file (AGENTS.md / CLAUDE.md)",
                    description=(
                        "No AGENTS.md, CLAUDE.md, or equivalent agent context file "
                        "found in the project root. Agents cannot discover project "
                        "conventions, architecture, commands, or testing instructions "
                        "without reading every source file."
                    ),
                    metrics={
                        "checked_files": agent_context_files,
                        "found": False,
                    },
                    remediation=(
                        "Create AGENTS.md with: project overview, architecture, "
                        "commands (install/test/lint), coding conventions, "
                        "and testing instructions."
                    ),
                    effort_hours=2.0,
                    confidence=0.95,
                    evidence=[
                        "Checked for AGENTS.md, CLAUDE.md, .cursorrules, .github/copilot-instructions.md"
                    ],
                )
            )

        # ── 2. .env.example check ─────────────────────────────────
        env_file = root / ".env"
        env_example = root / ".env.example"
        if env_file.exists() and not env_example.exists():
            findings.append(
                self._make_finding(
                    rule="missing-env-example",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.CONTEXT_PARITY,
                    severity=Severity.MEDIUM,
                    title="Missing .env.example (agents can't discover required env vars)",
                    description=(
                        ".env exists but .env.example is missing. Agents cannot "
                        "discover what environment variables are needed to run "
                        "the project without reading source code."
                    ),
                    file_path=str(env_file),
                    metrics={"env_file_exists": True, "env_example_exists": False},
                    remediation=(
                        "Create .env.example with all required environment variables "
                        "documented (without secrets). Add descriptions for each var."
                    ),
                    effort_hours=0.5,
                    confidence=0.95,
                    evidence=[".env exists but no .env.example found"],
                )
            )

        # ── 3. Swallowed errors ────────────────────────────────────
        source_files = [
            f for f in files if f.suffix in (".py", ".js", ".ts", ".go", ".rs", ".java")
        ]
        swallowed_count = 0
        swallowed_files: list[str] = []

        # Patterns that indicate errors are swallowed (agent can't see them)
        error_swallow_patterns: dict[str, list[str]] = {
            "python": [
                r"except\s*(?:Exception|BaseException)?\s*:\s*pass\b",
                r"except\s*(?:Exception|BaseException)?\s*:\s*$",
            ],
            "javascript": [
                r"catch\s*\([^)]*\)\s*\{\s*\}",
            ],
            "typescript": [
                r"catch\s*\([^)]*\)\s*\{\s*\}",
            ],
        }

        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            text = "".join(lines)
            language = LanguageDetector.detect(fp)
            file_swallows = 0
            if language == "go":
                file_swallows = _count_swallowed_go_errors(text)
            else:
                patterns = error_swallow_patterns.get(language, [])
                for pattern in patterns:
                    file_swallows += len(re.findall(pattern, text, re.MULTILINE))
            if file_swallows > 0:
                swallowed_count += file_swallows
                swallowed_files.append(str(fp))

        if swallowed_count > 0:
            severity = (
                Severity.HIGH
                if swallowed_count > 10
                else Severity.MEDIUM
                if swallowed_count > 3
                else Severity.LOW
            )
            findings.append(
                self._make_finding(
                    rule="swallowed-errors",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.CONTEXT_PARITY,
                    severity=severity,
                    title=f"Swallowed errors: {swallowed_count} silenced exceptions",
                    description=(
                        f"Found {swallowed_count} likely-discarded error checks "
                        f"across {len(swallowed_files)} files (empty `if err != nil` "
                        f"bodies, `_ = err`, or regex-matched empty catches in "
                        f"other languages). Agents cannot see failures when errors "
                        f"are silenced."
                    ),
                    metrics={
                        "swallowed_count": swallowed_count,
                        "affected_files": len(swallowed_files),
                        "files": swallowed_files[:15],
                    },
                    remediation=(
                        "Replace bare except/pass with proper error logging. "
                        "Use structured logging (JSON) so agents can parse "
                        "and respond to errors programmatically."
                    ),
                    effort_hours=cap_effort_hours(swallowed_count * 0.5),
                    confidence=0.7,
                    evidence=[
                        "Heuristic: Python/TS/JS use regex for empty/bare catches; "
                        "Go counts `if err != nil {` bodies that are empty or only `_ = err` "
                        "(see _count_swallowed_go_errors docstring for brace limits)."
                    ],
                )
            )

        # ── 4. Undocumented magic values ───────────────────────────
        magic_count = 0
        magic_files: list[str] = []

        for fp in source_files[:50]:  # Sample first 50 files
            lines = read_file_lines(fp)
            if not lines:
                continue
            text = "".join(lines)
            # Find hardcoded URLs, paths, ports, version strings
            magic_patterns = [
                (r"https?://[^\s\"']+", "hardcoded URL"),
                (r"/[a-z]+/[a-z]+/[a-z]+", "hardcoded path"),
                (r"port\s*=\s*\d{4,5}", "hardcoded port"),
            ]
            for pattern, _label in magic_patterns:
                matches = re.findall(pattern, text, re.IGNORECASE)
                if len(matches) > 3:  # More than 3 magic values in a file
                    magic_count += len(matches)
                    if str(fp) not in magic_files:
                        magic_files.append(str(fp))

        if magic_files:
            findings.append(
                self._make_finding(
                    rule="magic-values",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.CONTEXT_PARITY,
                    severity=Severity.LOW,
                    title=f"Undocumented magic values: {len(magic_files)} files",
                    description=(
                        f"{len(magic_files)} files contain hardcoded URLs, paths, "
                        f"or ports without configuration documentation. Agents "
                        f"cannot discover or override these values."
                    ),
                    metrics={
                        "files_with_magic_values": len(magic_files),
                        "files": magic_files[:10],
                    },
                    remediation=(
                        "Extract magic values into configuration files "
                        "(.env, config.yaml, settings.py) with documented defaults."
                    ),
                    effort_hours=cap_effort_hours(len(magic_files) * 1.0),
                    confidence=0.5,
                    evidence=[
                        "Heuristic: >3 hardcoded URLs, paths, or ports in a file suggests magic values"
                    ],
                )
            )

        return findings

    # ── Shared Workspace ───────────────────────────────────────────────

    def _scan_shared_workspace(self, files: list[Path]) -> list[DebtFinding]:
        """Detect isolation that prevents agents from sharing a workspace with humans.

        Flags:
        - Agent-only output directories (e.g., agent_output/, .agent-results/)
        - Hardcoded /tmp paths that agents can't share with users
        - Isolated data stores (agent-specific files/dirs not visible to users)
        - Excludes legitimate temp/cache directories (__pycache__, .git, etc.)
        """
        findings: list[DebtFinding] = []
        root = self.config.project_root

        # Known legitimate temp/cache directories — never flag these
        _LEGITIMATE_DIRS = {
            "__pycache__",
            ".git",
            ".github",
            "node_modules",
            "vendor",
            "venv",
            ".venv",
            ".tox",
            "dist",
            "build",
            "target",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            "coverage",
            ".next",
            ".nuxt",
            "migrations",
            ".todos",
        }

        # ── 1. Agent-only output directories ────────────────────────
        # Patterns that suggest agent-isolated output spaces
        agent_dir_patterns = [
            r"agent.output",
            r"agent.out",
            r"agent.result",
            r"\.agent",
            r"\.ai-output",
            r"ai.output",
        ]

        isolated_dirs: list[str] = []
        for inc_dir in self.config.include_dirs:
            dir_path = root / inc_dir
            if not dir_path.exists():
                continue
            for subdir in dir_path.rglob("*"):
                if not subdir.is_dir():
                    continue
                dirname = subdir.name.lower()
                # Skip legitimate dirs
                if dirname in _LEGITIMATE_DIRS or any(
                    p in _LEGITIMATE_DIRS for p in subdir.parts
                ):
                    continue
                # Check for agent-isolation patterns
                for pattern in agent_dir_patterns:
                    if re.search(pattern, dirname, re.IGNORECASE):
                        isolated_dirs.append(str(subdir.relative_to(root)))
                        break

        if isolated_dirs:
            findings.append(
                self._make_finding(
                    rule="isolated-agent-output",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.SHARED_WORKSPACE,
                    severity=Severity.MEDIUM,
                    title=f"Isolated agent output directories: {len(isolated_dirs)} found",
                    description=(
                        f"Found {len(isolated_dirs)} directories that appear to be "
                        f"agent-only output spaces. Agents and humans should share "
                        f"the same output artifacts: {', '.join(isolated_dirs[:5])}"
                    ),
                    metrics={
                        "isolated_directory_count": len(isolated_dirs),
                        "directories": isolated_dirs[:10],
                    },
                    remediation=(
                        "Merge agent output into the project's standard output "
                        "directories. Use a shared reports/ or output/ directory "
                        "that both humans and agents can access."
                    ),
                    effort_hours=cap_effort_hours(len(isolated_dirs) * 1.0),
                    confidence=0.65,
                    evidence=[
                        "Directory name matches agent-specific patterns (agent.output, .ai-output, etc.)"
                    ],
                )
            )

        # ── 2. Hardcoded /tmp paths ─────────────────────────────────
        source_files = [
            f for f in files if f.suffix in (".py", ".js", ".ts", ".go", ".rs")
        ]
        tmp_files: list[str] = []

        for fp in source_files:
            text = "".join(read_file_lines(fp))
            # Find hardcoded /tmp/ or /var/tmp/ paths in string literals
            tmp_matches = re.findall(
                r"['\"](/tmp/|/var/tmp/|tempfile\.gettempdir\(\))", text, re.IGNORECASE
            )
            if tmp_matches and str(fp) not in tmp_files:
                # Only flag if there's no os.path.join or config-based path nearby
                has_config = bool(
                    re.search(
                        r"(config|settings|env|os\.environ|getenv)", text, re.IGNORECASE
                    )
                )
                if not has_config:
                    tmp_files.append(str(fp))

        if tmp_files:
            findings.append(
                self._make_finding(
                    rule="hardcoded-tmp-paths",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.SHARED_WORKSPACE,
                    severity=Severity.LOW,
                    title=f"Hardcoded /tmp paths: {len(tmp_files)} files",
                    description=(
                        f"{len(tmp_files)} files use hardcoded /tmp paths without "
                        f"configurable alternatives. Agents may write to temp "
                        f"directories that users cannot access."
                    ),
                    metrics={
                        "files_with_tmp_paths": len(tmp_files),
                        "files": tmp_files[:10],
                    },
                    remediation=(
                        "Replace hardcoded /tmp paths with configurable output "
                        "directories. Use project-relative paths so agents and "
                        "users share the same filesystem artifacts."
                    ),
                    effort_hours=cap_effort_hours(len(tmp_files) * 0.5),
                    confidence=0.6,
                    evidence=[
                        "Hardcoded /tmp/ or /var/tmp/ paths found without config/env references nearby"
                    ],
                )
            )

        # ── 3. Agent-specific data stores ──────────────────────────
        # Check for directories that suggest agent-only data
        agent_data_patterns = [
            r"\.agent-data",
            r"agent.db",
            r"agent-state",
            r"\.ai-cache",
            r"llm-cache",
        ]

        agent_data_dirs: list[str] = []
        for inc_dir in self.config.include_dirs:
            dir_path = root / inc_dir
            if not dir_path.exists():
                continue
            for subdir in dir_path.rglob("*"):
                if not subdir.is_dir():
                    continue
                dirname = subdir.name.lower()
                if dirname in _LEGITIMATE_DIRS:
                    continue
                for pattern in agent_data_patterns:
                    if re.search(pattern, dirname, re.IGNORECASE):
                        agent_data_dirs.append(str(subdir.relative_to(root)))
                        break

        if agent_data_dirs:
            findings.append(
                self._make_finding(
                    rule="agent-only-data-store",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.SHARED_WORKSPACE,
                    severity=Severity.MEDIUM,
                    title=f"Agent-only data stores: {len(agent_data_dirs)} found",
                    description=(
                        f"Found {len(agent_data_dirs)} directories that store "
                        f"agent-specific state or data. These create a split "
                        f"between agent and human workspaces."
                    ),
                    metrics={
                        "agent_data_store_count": len(agent_data_dirs),
                        "directories": agent_data_dirs[:10],
                    },
                    remediation=(
                        "Store agent state in the project's standard data "
                        "location (e.g., a .state/ directory tracked in gitignore). "
                        "Ensure both agents and humans can read/write the same data."
                    ),
                    effort_hours=cap_effort_hours(len(agent_data_dirs) * 1.5),
                    confidence=0.65,
                    evidence=[
                        "Directory name matches agent data patterns (.agent-data, llm-cache, etc.)"
                    ],
                )
            )

        return findings

    # ── Tool Design ────────────────────────────────────────────────────

    def _scan_tool_design(self, files: list[Path]) -> list[DebtFinding]:
        """Detect poor tool primitives for agent consumption.

        Checks for:
        - Workflow tools: functions bundling multiple operations vs. primitives
        - CRUD gaps: Create/Read without Update/Delete in the same module
        - Static constraints: hardcoded enums/lists where dynamic query needed
        - Hidden capabilities: public functions without documentation
        """
        findings: list[DebtFinding] = []
        source_files = [f for f in files if f.suffix in (".py", ".js", ".ts")]

        # ── 1. Workflow tools (too many params or multi-action names) ─
        workflow_tools: list[dict[str, Any]] = []
        workflow_name_patterns = [
            r"do_.+_and_.+",
            r"process_all",
            r"run_everything",
            r"build_and_.+",
            r"fetch_and_.+",
            r"create_and_.+",
        ]

        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            text = "".join(lines)

            for match in re.finditer(r"^def\s+(\w+)\s*\(([^)]*)\)", text, re.MULTILINE):
                func_name = match.group(1)
                params_str = match.group(2)
                params = [p.strip() for p in params_str.split(",") if p.strip()]
                actual_params = [p for p in params if p not in ("self", "cls")]
                line_no = text[: match.start()].count("\n") + 1

                is_workflow = False
                reason = ""

                # Check for multi-action name
                for pattern in workflow_name_patterns:
                    if re.search(pattern, func_name, re.IGNORECASE):
                        is_workflow = True
                        reason = f"multi-action name '{func_name}'"
                        break

                # Check for too many parameters (>8 suggests bundling)
                if not is_workflow and len(actual_params) > 8:
                    is_workflow = True
                    reason = f"{len(actual_params)} parameters"

                if is_workflow:
                    workflow_tools.append(
                        {
                            "function": func_name,
                            "file": str(fp),
                            "line": line_no,
                            "param_count": len(actual_params),
                            "reason": reason,
                        }
                    )

        if workflow_tools:
            severity = Severity.HIGH if len(workflow_tools) > 5 else Severity.MEDIUM
            findings.append(
                self._make_finding(
                    rule="workflow-tools",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.TOOL_DESIGN,
                    severity=severity,
                    title=f"Workflow tools: {len(workflow_tools)} functions bundle operations",
                    description=(
                        f"Found {len(workflow_tools)} functions that appear to encode "
                        f"multi-step workflows instead of atomic primitives. Agents "
                        f"need composable primitives, not monolithic operations."
                    ),
                    metrics={
                        "workflow_tool_count": len(workflow_tools),
                        "tools": workflow_tools[:15],
                    },
                    remediation=(
                        "Decompose workflow functions into atomic primitives "
                        "(one operation per function). Let agents compose "
                        "primitives into workflows via prompts, not code."
                    ),
                    effort_hours=cap_effort_hours(len(workflow_tools) * 3.0),
                    confidence=0.6,
                    evidence=[
                        "Heuristic: multi-action function names or >8 parameters suggest workflow bundling"
                    ],
                )
            )

        # ── 2. CRUD gaps (Create/Read without Update/Delete) ─────────
        crud_gaps: list[dict[str, Any]] = []
        crud_verbs = {
            "create": r"\b(create|add|new|insert|post)\b",
            "read": r"\b(read|get|fetch|find|list|query|search)\b",
            "update": r"\b(update|edit|modify|patch|put)\b",
            "delete": r"\b(delete|remove|destroy|drop)\b",
        }

        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            text = "".join(lines)
            func_names = re.findall(r"^def\s+(\w+)\s*\(", text, re.MULTILINE)

            if len(func_names) < 3:
                continue

            # Check which CRUD operations are present
            present = {}
            for op, pattern in crud_verbs.items():
                present[op] = any(
                    re.search(pattern, name, re.IGNORECASE) for name in func_names
                )

            # Flag if Create+Read exist but no Update or Delete
            if present.get("create") and present.get("read"):
                missing = [op for op, found in present.items() if not found]
                if missing:
                    crud_gaps.append(
                        {
                            "file": str(fp),
                            "function_count": len(func_names),
                            "present": [k for k, v in present.items() if v],
                            "missing": missing,
                        }
                    )

        if crud_gaps:
            findings.append(
                self._make_finding(
                    rule="crud-gaps",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.TOOL_DESIGN,
                    severity=Severity.LOW,
                    title=f"CRUD gaps: {len(crud_gaps)} modules with incomplete operations",
                    description=(
                        f"{len(crud_gaps)} modules have Create/Read operations "
                        f"but are missing Update and/or Delete operations. Agents "
                        f"need full CRUD primitives to manage entities."
                    ),
                    metrics={
                        "crud_gap_count": len(crud_gaps),
                        "modules": crud_gaps[:10],
                    },
                    remediation=(
                        "Add missing CRUD operations (Update, Delete) to modules "
                        "that have Create/Read. Ensure each entity has complete "
                        "lifecycle management through composable primitives."
                    ),
                    effort_hours=cap_effort_hours(len(crud_gaps) * 4.0),
                    confidence=0.5,
                    evidence=[
                        "Heuristic: Create/Read verb patterns detected without Update/Delete patterns"
                    ],
                )
            )

        # ── 3. Static constraints (hardcoded lists/enums) ───────────
        static_constraints: list[dict[str, Any]] = []
        static_patterns = [
            r"(\w+)\s*=\s*\[[^]]*\]",  # hardcoded list
            r"(\w+)\s*=\s*\{[^}]*\}",  # hardcoded dict
        ]

        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            text = "".join(lines)

            for pattern in static_patterns:
                for match in re.finditer(pattern, text, re.MULTILINE):
                    var_name = match.group(1)
                    value = match.group(0)
                    line_no = text[: match.start()].count("\n") + 1

                    # Only flag if it looks like something that should be dynamic
                    # (has multiple items, looks like a list of options/ids)
                    items = re.findall(r"['\"]([^'\"]+)['\"]", value)
                    if len(items) >= 3 and not var_name.startswith("_"):
                        static_constraints.append(
                            {
                                "variable": var_name,
                                "file": str(fp),
                                "line": line_no,
                                "item_count": len(items),
                                "sample_items": items[:5],
                            }
                        )

        if static_constraints:
            findings.append(
                self._make_finding(
                    rule="static-constraints",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.TOOL_DESIGN,
                    severity=Severity.LOW,
                    title=f"Static constraints: {len(static_constraints)} hardcoded lists",
                    description=(
                        f"{len(static_constraints)} hardcoded lists or enums found. "
                        f"Agents expect dynamic discovery — hardcoded values force "
                        f"agents to read source code to discover valid options."
                    ),
                    metrics={
                        "static_constraint_count": len(static_constraints),
                        "constraints": static_constraints[:10],
                    },
                    remediation=(
                        "Replace hardcoded lists with dynamic discovery: "
                        "API endpoints that list valid options, --list-* CLI flags, "
                        "or self-documenting enums that agents can query."
                    ),
                    effort_hours=cap_effort_hours(len(static_constraints) * 1.0),
                    confidence=0.55,
                    evidence=[
                        "Heuristic: hardcoded lists/dicts with >=3 string items may need dynamic discovery"
                    ],
                )
            )

        # ── 4. Hidden capabilities (no docstrings on public functions) ─
        hidden: list[dict[str, Any]] = []
        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            text = "".join(lines)

            for match in re.finditer(r"^def\s+(\w+)\s*\(([^)]*)\)", text, re.MULTILINE):
                func_name = match.group(1)
                if func_name.startswith("_"):
                    continue  # Private functions are expected to be undocumented

                line_no = text[: match.start()].count("\n") + 1
                # Check for docstring in next 5 lines
                post = text[match.end() : match.end() + 500]
                has_docstring = bool(re.search(r'"""', post[:200]))

                if not has_docstring:
                    hidden.append(
                        {
                            "function": func_name,
                            "file": str(fp),
                            "line": line_no,
                        }
                    )

        if hidden:
            severity = (
                Severity.HIGH
                if len(hidden) > 20
                else Severity.MEDIUM
                if len(hidden) > 10
                else Severity.LOW
            )
            findings.append(
                self._make_finding(
                    rule="hidden-capabilities",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.TOOL_DESIGN,
                    severity=severity,
                    title=f"Hidden capabilities: {len(hidden)} public functions lack docstrings",
                    description=(
                        f"{len(hidden)} public functions have no docstrings. Agents "
                        f"cannot discover what these functions do, what parameters "
                        f"they accept, or what they return without reading the source."
                    ),
                    metrics={
                        "hidden_count": len(hidden),
                        "functions": hidden[:20],
                    },
                    remediation=(
                        "Add docstrings to all public functions. Include: "
                        "description, Args, Returns, and Raises sections. "
                        "This enables agents to discover capabilities via prompts."
                    ),
                    effort_hours=cap_effort_hours(len(hidden) * 0.25),
                    confidence=0.8,
                    evidence=[
                        "Public functions without docstrings detected via regex; private (_) functions excluded"
                    ],
                )
            )

        return findings

    # ── Capability Discovery ───────────────────────────────────────────

    def _scan_capability_discovery(self, files: list[Path]) -> list[DebtFinding]:
        """Detect missing self-describing capabilities.

        Checks whether actions can be discovered by agents — via
        --help output, OpenAPI/Swagger specs, or self-documenting APIs.
        """
        findings: list[DebtFinding] = []
        source_files = [
            f for f in files if f.suffix in (".py", ".js", ".ts", ".go", ".rs")
        ]

        # Collect actions with their accessibility signals
        undiscoverable: list[dict[str, Any]] = []
        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            language = LanguageDetector.detect(fp)
            actions = _find_actions(lines, language, fp)
            for action in actions:
                access = _check_agent_accessibility(lines, language, action)
                # Capability discovery gap: no docstring AND no help flag
                if not access["has_docstring"] and not access["has_help_flag"]:
                    undiscoverable.append(
                        {
                            "action_name": action["action_name"],
                            "action_type": action["action_type"],
                            "location": f"{action['file_path']}:{action['line_number']}",
                            "has_type_hints": access["has_type_hints"],
                            "has_json_output": access["has_json_output"],
                        }
                    )

        if undiscoverable:
            severity = (
                Severity.HIGH
                if len(undiscoverable) > 10
                else Severity.MEDIUM
                if len(undiscoverable) > 3
                else Severity.LOW
            )
            findings.append(
                self._make_finding(
                    rule="undiscoverable-actions",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.CAPABILITY_DISCOVERY,
                    severity=severity,
                    title=f"Undiscoverable actions: {len(undiscoverable)} actions without docs or help",
                    description=(
                        f"{len(undiscoverable)} user-facing actions have neither docstrings "
                        f"nor --help output. Agents cannot discover what these actions do "
                        f"or how to invoke them."
                    ),
                    metrics={
                        "undiscoverable_count": len(undiscoverable),
                        "undiscoverable_actions": undiscoverable[:20],
                    },
                    remediation=(
                        "Add docstrings, --help output, or OpenAPI annotations to "
                        "every user-facing action so agents can discover capabilities "
                        "without reading source code."
                    ),
                    effort_hours=cap_effort_hours(len(undiscoverable) * 0.5),
                    confidence=0.65,
                    evidence=[
                        "Actions with neither docstring nor --help flag per language patterns"
                    ],
                )
            )

        return findings

    # ── Agent Execution ────────────────────────────────────────────────

    def _scan_agent_execution(self, files: list[Path]) -> list[DebtFinding]:
        """Detect missing resumability, idempotency, or error recovery.

        Checks for:
        - Void functions: no return value means agents can't see completion
        - Missing checkpoint/state: long functions without intermediate saves
        - Missing idempotency signals: no --force or --skip-existing flags
        - No structured completion: functions that don't return parseable results
        """
        findings: list[DebtFinding] = []
        source_files = [f for f in files if f.suffix in (".py", ".js", ".ts")]

        # ── 1. Void functions (no completion signal) ─────────────────
        # Functions returning None with no side-effect documentation
        void_functions: list[dict[str, Any]] = []

        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            text = "".join(lines)

            for match in re.finditer(
                r"^def\s+(\w+)\s*\(([^)]*)\)(?:\s*->\s*None)?\s*:", text, re.MULTILINE
            ):
                func_name = match.group(1)
                if func_name.startswith("_"):
                    continue
                line_no = text[: match.start()].count("\n") + 1

                # Check for explicit return None or no return at all
                func_body_start = match.end()
                # Find the function body (up to next top-level def or EOF)
                next_def = re.search(r"^def\s+", text[func_body_start:], re.MULTILINE)
                body_end = func_body_start + next_def.start() if next_def else len(text)
                body = text[func_body_start:body_end]

                # Check for return statements
                has_return = bool(re.search(r"^\s+return\s", body, re.MULTILINE))
                # Check for yield or print (implies output side effect)
                has_output = bool(
                    re.search(
                        r"^\s+(?:print|yield|write|save|dump)\b", body, re.MULTILINE
                    )
                )
                # Check for exception raise (error signaling)
                has_raise = bool(re.search(r"^\s+raise\s", body, re.MULTILINE))

                if not has_return and not has_output and not has_raise:
                    void_functions.append(
                        {
                            "function": func_name,
                            "file": str(fp),
                            "line": line_no,
                        }
                    )

        if void_functions:
            severity = (
                Severity.HIGH
                if len(void_functions) > 15
                else Severity.MEDIUM
                if len(void_functions) > 5
                else Severity.LOW
            )
            findings.append(
                self._make_finding(
                    rule="void-functions",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.AGENT_EXECUTION,
                    severity=severity,
                    title=f"No completion signal: {len(void_functions)} functions return nothing",
                    description=(
                        f"{len(void_functions)} public functions have no return value, "
                        f"output, or exception. Agents cannot determine whether these "
                        f"functions succeeded, failed, or produced any result."
                    ),
                    metrics={
                        "void_function_count": len(void_functions),
                        "functions": void_functions[:20],
                    },
                    remediation=(
                        "Add structured return values (dict with status/result/error) "
                        "to all public functions. Even simple success/failure signals "
                        "let agents know whether to continue or retry."
                    ),
                    effort_hours=cap_effort_hours(len(void_functions) * 0.5),
                    confidence=0.7,
                    evidence=[
                        "Functions with no return, yield, print, write, save, dump, or raise statements"
                    ],
                )
            )

        # ── 2. Missing idempotency signals ──────────────────────────
        # CLI tools without --force or --skip-existing flags
        idempotency_gaps: list[dict[str, Any]] = []

        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            text = "".join(lines)

            # Check for CLI tools (argparse/click) without idempotency flags
            has_cli = bool(
                re.search(
                    r"(argparse|ArgumentParser|add_argument|click\.command|@cli\.)",
                    text,
                    re.IGNORECASE,
                )
            )
            if not has_cli:
                continue

            has_force = bool(
                re.search(
                    r"--force|--skip-existing|--overwrite|--if-not-exists",
                    text,
                    re.IGNORECASE,
                )
            )
            has_idempotent = bool(
                re.search(r"idempotent|idempotency", text, re.IGNORECASE)
            )

            if not has_force and not has_idempotent:
                idempotency_gaps.append(
                    {
                        "file": str(fp),
                        "tool_type": "CLI" if "argparse" in text.lower() else "command",
                    }
                )

        if idempotency_gaps:
            findings.append(
                self._make_finding(
                    rule="missing-idempotency",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.AGENT_EXECUTION,
                    severity=Severity.LOW,
                    title=f"Missing idempotency: {len(idempotency_gaps)} CLI tools without safe retry",
                    description=(
                        f"{len(idempotency_gaps)} CLI tools have no --force, "
                        f"--skip-existing, or idempotency markers. Agents cannot "
                        f"safely retry operations without side effects."
                    ),
                    metrics={
                        "idempotency_gap_count": len(idempotency_gaps),
                        "tools": idempotency_gaps[:10],
                    },
                    remediation=(
                        "Add --force/--skip-existing flags to CLI commands. "
                        "Design operations to be idempotent — running them "
                        "twice should produce the same result as running once."
                    ),
                    effort_hours=cap_effort_hours(len(idempotency_gaps) * 2.0),
                    confidence=0.6,
                    evidence=[
                        "CLI tools detected (argparse/click) without --force or --skip-existing flags"
                    ],
                )
            )

        # ── 3. No checkpoint/state for long operations ──────────────
        # Functions >100 lines without save/checkpoint patterns
        long_no_checkpoint: list[dict[str, Any]] = []

        for fp in source_files:
            lines = read_file_lines(fp)
            if not lines:
                continue
            text = "".join(lines)

            for match in re.finditer(r"^def\s+(\w+)\s*\(([^)]*)\)", text, re.MULTILINE):
                func_name = match.group(1)
                if func_name.startswith("_"):
                    continue
                line_no = text[: match.start()].count("\n") + 1

                # Find the function body
                func_body_start = match.end()
                next_def = re.search(r"^def\s+", text[func_body_start:], re.MULTILINE)
                body_end = func_body_start + next_def.start() if next_def else len(text)
                body = text[func_body_start:body_end]
                body_lines = body.count("\n")

                # Only check functions over 50 lines
                if body_lines < 50:
                    continue

                # Check for checkpoint/save/state patterns
                has_checkpoint = bool(
                    re.search(
                        r"(checkpoint|save_state|dump|serialize|write.*file|persist)",
                        body,
                        re.IGNORECASE,
                    )
                )

                if not has_checkpoint:
                    long_no_checkpoint.append(
                        {
                            "function": func_name,
                            "file": str(fp),
                            "line": line_no,
                            "body_lines": body_lines,
                        }
                    )

        if long_no_checkpoint:
            findings.append(
                self._make_finding(
                    rule="no-checkpoint",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.AGENT_EXECUTION,
                    severity=Severity.MEDIUM,
                    title=f"No checkpoint: {len(long_no_checkpoint)} long functions without state save",
                    description=(
                        f"{len(long_no_checkpoint)} functions are over 50 lines "
                        f"but have no checkpoint, save, or persistence patterns. "
                        f"Agents cannot resume these operations mid-execution."
                    ),
                    metrics={
                        "long_no_checkpoint_count": len(long_no_checkpoint),
                        "functions": long_no_checkpoint[:15],
                    },
                    remediation=(
                        "Add checkpoint/save patterns to long-running operations. "
                        "Write intermediate state to disk so agents can resume "
                        "from the last checkpoint instead of restarting."
                    ),
                    effort_hours=cap_effort_hours(len(long_no_checkpoint) * 3.0),
                    confidence=0.6,
                    evidence=[
                        "Functions >50 lines without checkpoint, save_state, dump, serialize, or persist patterns"
                    ],
                )
            )

        return findings

    # ── Prompt-Native ──────────────────────────────────────────────────

    def _scan_prompt_native(self, files: list[Path]) -> list[DebtFinding]:
        """Detect missing AGENTS.md, poor context docs, or no inline guidance.

        Checks for:
        - Missing .cursorrules or agent instruction files
        - Missing inline context injection points (config, env, setup docs)
        - No package ecosystem context (pyproject.toml, package.json without docs)
        """
        findings: list[DebtFinding] = []
        root = self.config.project_root

        # ── 1. Agent instruction files ──────────────────────────────
        instruction_files = [
            ".cursorrules",
            ".cursor/rules",
            ".windsurfrules",
            ".github/copilot-instructions.md",
            "CLAUDE.md",
        ]
        has_instructions = any((root / f).exists() for f in instruction_files)

        if not has_instructions:
            findings.append(
                self._make_finding(
                    rule="missing-agent-instructions",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.PROMPT_NATIVE,
                    severity=Severity.MEDIUM,
                    title="Missing agent instruction files (.cursorrules / copilot-instructions)",
                    description=(
                        "No .cursorrules, .windsurfrules, or copilot instructions "
                        "found. These files give agents per-project behavioral guidance "
                        "beyond what AGENTS.md provides."
                    ),
                    metrics={
                        "checked_files": instruction_files,
                        "found": False,
                    },
                    remediation=(
                        "Create .cursorrules with: coding style preferences, "
                        "testing conventions, commit message format, and any "
                        "project-specific agent guidance."
                    ),
                    effort_hours=0.5,
                    confidence=0.9,
                    evidence=[
                        "Checked for .cursorrules, .cursor/rules, .windsurfrules, .github/copilot-instructions.md, CLAUDE.md"
                    ],
                )
            )

        # ── 2. Missing context injection ────────────────────────────
        # Check for README with setup instructions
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
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.PROMPT_NATIVE,
                    severity=Severity.HIGH,
                    title="Missing README — agents can't discover setup context",
                    description=(
                        "No README file found. Agents cannot discover how to "
                        "install, configure, or run the project without reading "
                        "every source file or config."
                    ),
                    metrics={},
                    remediation=(
                        "Create README.md with: project overview, prerequisites, "
                        "installation steps, quick start, and links to docs."
                    ),
                    effort_hours=2.0,
                    confidence=0.95,
                    evidence=[
                        "No README.md, README.rst, README.txt, or README found in project root"
                    ],
                )
            )

        # ── 3. Missing ecosystem context ────────────────────────────
        # Check if pyproject.toml/package.json exists but no contributing guide
        has_package_file = (
            (root / "pyproject.toml").exists()
            or (root / "setup.py").exists()
            or (root / "package.json").exists()
        )
        has_contributing = any(
            (root / name).exists() for name in ["CONTRIBUTING.md", "CONTRIBUTING.rst"]
        )

        if has_package_file and not has_contributing:
            findings.append(
                self._make_finding(
                    rule="missing-contributing",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.PROMPT_NATIVE,
                    severity=Severity.LOW,
                    title="Missing CONTRIBUTING guide — agents lack contribution context",
                    description=(
                        "Package ecosystem files found but no CONTRIBUTING guide. "
                        "Agents cannot discover code style, PR process, or testing "
                        "requirements without trial and error."
                    ),
                    metrics={},
                    remediation=(
                        "Create CONTRIBUTING.md with: development setup, "
                        "code style, PR process, testing requirements, "
                        "and commit conventions."
                    ),
                    effort_hours=1.0,
                    confidence=0.9,
                    evidence=[
                        "Package files (pyproject.toml/setup.py/package.json) found but no CONTRIBUTING.md"
                    ],
                )
            )

        return findings

    # ── Agent Testing ──────────────────────────────────────────────────

    def _scan_agent_testing(self, files: list[Path]) -> list[DebtFinding]:
        """Detect missing tests for agent workflows.

        Checks for:
        - Missing test files for CLI/API entry points
        - CLI tools without any test coverage
        - No agent-focused test patterns (resumability, idempotency, parity)
        """
        findings: list[DebtFinding] = []
        root = self.config.project_root

        # ── 1. Identify source files with agent-facing surfaces ─────
        agent_surface_files: list[Path] = []
        for fp in files:
            if fp.suffix not in (".py", ".js", ".ts"):
                continue
            text = "".join(read_file_lines(fp))
            # Files with CLI entry points, API routes, or tool definitions
            if re.search(
                r"(argparse|click\.command|@app\.route|@router\.|def main\b|@cli\.)",
                text,
                re.IGNORECASE,
            ):
                agent_surface_files.append(fp)

        if not agent_surface_files:
            return findings

        # ── 2. Check for corresponding test files ───────────────────
        untested_surfaces: list[str] = []
        test_dir = None
        for d in ["tests", "test", "spec", "__tests__"]:
            candidate = root / d
            if candidate.is_dir():
                test_dir = candidate
                break

        for sf in agent_surface_files:
            stem = sf.stem
            rel = str(sf.relative_to(root))

            # Check common test naming conventions
            has_test = False
            if test_dir:
                for test_name in [f"test_{stem}.py", f"{stem}_test.py"]:
                    if (test_dir / test_name).exists():
                        has_test = True
                        break

            if not has_test:
                untested_surfaces.append(rel)

        if untested_surfaces:
            severity = Severity.HIGH if len(untested_surfaces) > 5 else Severity.MEDIUM
            findings.append(
                self._make_finding(
                    rule="untested-agent-surfaces",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.AGENT_TESTING,
                    severity=severity,
                    title=f"Untested agent surfaces: {len(untested_surfaces)} CLI/API files without tests",
                    description=(
                        f"{len(untested_surfaces)} files with agent-facing surfaces "
                        f"(CLI, API routes) have no corresponding test files. Agents "
                        f"cannot verify behavior without tests to run."
                    ),
                    metrics={
                        "untested_count": len(untested_surfaces),
                        "total_agent_surfaces": len(agent_surface_files),
                        "files": untested_surfaces[:15],
                    },
                    remediation=(
                        "Add tests for each agent-facing surface. Include: "
                        "CLI integration tests, action parity tests, "
                        "idempotency tests, and resumability tests."
                    ),
                    effort_hours=cap_effort_hours(len(untested_surfaces) * 2.0),
                    confidence=0.75,
                    evidence=[
                        "Agent-facing files (CLI/API) without corresponding test_*.py or *_test.py files"
                    ],
                )
            )

        # ── 3. No test directory at all ─────────────────────────────
        if not test_dir:
            findings.append(
                self._make_finding(
                    rule="no-test-directory",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.AGENT_TESTING,
                    severity=Severity.HIGH,
                    title="No test directory — agents can't verify changes",
                    description=(
                        "No tests/ or test/ directory found. Agents cannot run "
                        "tests to verify their changes are correct, making every "
                        "code modification a blind operation."
                    ),
                    metrics={
                        "test_dirs_checked": ["tests", "test", "spec", "__tests__"]
                    },
                    remediation=(
                        "Create a tests/ directory with at minimum: "
                        "CLI smoke tests, unit tests for core logic, "
                        "and integration tests for agent workflows."
                    ),
                    effort_hours=4.0,
                    confidence=0.95,
                    evidence=["No tests/, test/, spec/, or __tests__/ directory found"],
                )
            )

        return findings

    # ── Optional Mobile Checks ────────────────────────────────────────

    def _scan_mobile_checks(self, files: list[Path]) -> list[DebtFinding]:
        """Emit optional mobile-specific agent workflow findings.

        These checks only run when a mobile-oriented rule pack is enabled and
        the repository appears to contain mobile code. They stay advisory-first
        to avoid creating noise for non-mobile projects.
        """
        findings: list[DebtFinding] = []
        if not self._mobile_checks_enabled(files):
            return findings

        relevant = [
            fp
            for fp in files
            if fp.suffix in {".swift", ".kt", ".java", ".ts", ".tsx", ".js", ".jsx"}
        ]
        text = "\n".join("".join(read_file_lines(fp)) for fp in relevant)
        normalized = text.lower()

        if not self._has_any(
            normalized,
            (
                "backgroundtask",
                "beginbackgroundtask",
                "workmanager",
                "bgapprefresh",
                "checkpoint",
                "save_state",
                "resume",
            ),
        ):
            findings.append(
                self._make_finding(
                    rule="mobile-no-checkpoint",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.AGENT_EXECUTION,
                    severity=Severity.LOW,
                    title="Mobile flows lack visible checkpoint/resume signals",
                    description=(
                        "Mobile-targeted code was detected, but no clear background "
                        "checkpoint/resume or state-save signals were found. Agents "
                        "operating on long-running mobile workflows need explicit "
                        "pause/resume boundaries."
                    ),
                    remediation=(
                        "Add checkpoint/save-state hooks for long-running mobile "
                        "operations and document how interrupted work resumes."
                    ),
                    effort_hours=2.0,
                    confidence=0.55,
                    evidence=[
                        "Mobile pack enabled and mobile code detected, but no background task / checkpoint markers were found."
                    ],
                )
            )

        if self._has_any(
            normalized,
            (
                "permission",
                "permissionsandroid",
                "requestauthorization",
                "requestpermission",
            ),
        ) and not self._has_any(
            normalized, ("--json", "tool", "bridge", "command", "intent")
        ):
            findings.append(
                self._make_finding(
                    rule="mobile-permission-tool-gap",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.ACTION_PARITY,
                    severity=Severity.LOW,
                    title="Mobile permission flows lack obvious tool mediation",
                    description=(
                        "Permission-related mobile code was detected, but no clear "
                        "tool/bridge mediation signals were found. Agents need a "
                        "way to request or simulate permission-gated actions "
                        "through explicit tools."
                    ),
                    remediation=(
                        "Expose permission-dependent mobile actions through explicit "
                        "tool/bridge surfaces and document expected permission states."
                    ),
                    effort_hours=2.0,
                    confidence=0.55,
                    evidence=[
                        "Permission request markers detected without clear tool/bridge mediation markers."
                    ],
                )
            )

        if self._has_any(
            normalized,
            ("fetch(", "urlsession", "okhttp", "retrofit", "axios", "supabase"),
        ) and not self._has_any(
            normalized, ("offline", "cache", "reachability", "netinfo", "nwpathmonitor")
        ):
            findings.append(
                self._make_finding(
                    rule="mobile-offline-gap",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.CONTEXT_PARITY,
                    severity=Severity.LOW,
                    title="Mobile network flows lack obvious offline degradation signals",
                    description=(
                        "Network-heavy mobile code was detected without clear "
                        "offline/cache/reachability markers. Agents need to know "
                        "how workflows degrade when connectivity drops."
                    ),
                    remediation=(
                        "Add offline/cache/reachability handling or document how "
                        "mobile flows degrade under poor connectivity."
                    ),
                    effort_hours=2.0,
                    confidence=0.55,
                    evidence=[
                        "Network client markers detected without offline/cache/reachability markers."
                    ],
                )
            )

        if self._has_any(
            normalized,
            ("sync", "upload", "download", "fetch(", "urlsession", "retrofit"),
        ) and not self._has_any(
            normalized, ("batch", "chunk", "debounce", "backoff", "retry")
        ):
            findings.append(
                self._make_finding(
                    rule="mobile-no-batching",
                    category=DebtCategory.AGENT_NATIVE,
                    subcategory=DebtSubcategory.TOOL_DESIGN,
                    severity=Severity.LOW,
                    title="Mobile sync flows lack obvious batching/backoff signals",
                    description=(
                        "Mobile sync/upload behavior was detected without clear "
                        "batching, chunking, or backoff markers. Agents need "
                        "cost-aware primitives for constrained mobile networks."
                    ),
                    remediation=(
                        "Add batching/chunking/backoff controls for mobile sync "
                        "operations or document how they are applied."
                    ),
                    effort_hours=2.0,
                    confidence=0.55,
                    evidence=[
                        "Sync/upload/network markers detected without batching/backoff markers."
                    ],
                )
            )

        return findings

    def _mobile_checks_enabled(self, files: list[Path]) -> bool:
        """Return True only when mobile checks are explicitly enabled and relevant."""
        enabled = {
            pack.lower().strip()
            for pack in getattr(self.config.rule_packs, "enabled", [])
        }
        if not (enabled & self._MOBILE_PACK_IDS):
            return False

        return self._has_mobile_markers(files)

    def _has_mobile_markers(self, files: list[Path]) -> bool:
        """Return True when the repo appears to contain mobile code/artifacts."""
        root = self.config.project_root
        if any(
            (root / name).exists()
            for name in ("ios", "android", "app.json", "expo.json")
        ):
            return True

        if any(fp.suffix in {".swift", ".kt"} for fp in files):
            return True

        package_json = root / "package.json"
        if package_json.exists():
            try:
                package_text = package_json.read_text(encoding="utf-8").lower()
            except Exception:
                package_text = ""
            if any(
                marker in package_text
                for marker in ("react-native", '"expo"', "@expo/")
            ):
                return True

        return False

    @staticmethod
    def _has_any(text: str, markers: tuple[str, ...]) -> bool:
        """Return True when any literal marker is present in normalized text."""
        return any(marker in text for marker in markers)
