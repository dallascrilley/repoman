"""Agent-Native Debt Scanner — detects code hostile to AI agent workflows.

Checks for patterns that make software usable by humans but hostile to agents:
missing action/context parity, isolated workspaces, poor tool primitives,
hidden capabilities, no resumability, and no agent-native tests.

Category: agent_native (td-56c5e2)
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from tech_debt_scanner.models import DebtCategory, DebtFinding, DebtSubcategory, Severity
from tech_debt_scanner.scanners.base import BaseScanner

if TYPE_CHECKING:
    from tech_debt_scanner.config import ScannerConfig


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

        return findings

    # ── Action Parity ──────────────────────────────────────────────────

    def _scan_action_parity(self, files: list[Path]) -> list[DebtFinding]:
        """Detect gaps where agents cannot perform actions a human can."""
        findings: list[DebtFinding] = []
        # TODO: td-d6f197 — Build agent capability map detector
        return findings

    # ── Context Parity ─────────────────────────────────────────────────

    def _scan_context_parity(self, files: list[Path]) -> list[DebtFinding]:
        """Detect gaps where agents lack context that humans get."""
        findings: list[DebtFinding] = []
        # TODO: td-ae191b — Detect context parity and injection gaps
        return findings

    # ── Shared Workspace ───────────────────────────────────────────────

    def _scan_shared_workspace(self, files: list[Path]) -> list[DebtFinding]:
        """Detect isolation that prevents agents from working in the same workspace."""
        findings: list[DebtFinding] = []
        # TODO: td-400c30 — Detect shared workspace isolation debt
        return findings

    # ── Tool Design ────────────────────────────────────────────────────

    def _scan_tool_design(self, files: list[Path]) -> list[DebtFinding]:
        """Detect poor tool primitives for agent consumption."""
        findings: list[DebtFinding] = []
        # TODO: td-252021 — Detect agent tool design debt
        return findings

    # ── Capability Discovery ───────────────────────────────────────────

    def _scan_capability_discovery(self, files: list[Path]) -> list[DebtFinding]:
        """Detect missing self-describing capabilities."""
        findings: list[DebtFinding] = []
        # TODO: td-d6f197 — Build agent capability map detector
        return findings

    # ── Agent Execution ────────────────────────────────────────────────

    def _scan_agent_execution(self, files: list[Path]) -> list[DebtFinding]:
        """Detect missing resumability, idempotency, or error recovery."""
        findings: list[DebtFinding] = []
        # TODO: td-6e1aae — Detect agent execution and resumability debt
        return findings

    # ── Prompt-Native ──────────────────────────────────────────────────

    def _scan_prompt_native(self, files: list[Path]) -> list[DebtFinding]:
        """Detect missing AGENTS.md, poor context docs, or no inline guidance."""
        findings: list[DebtFinding] = []
        # TODO: td-b8c9e0 — Document agent-native debt rule pack
        return findings

    # ── Agent Testing ──────────────────────────────────────────────────

    def _scan_agent_testing(self, files: list[Path]) -> list[DebtFinding]:
        """Detect missing tests for agent workflows."""
        findings: list[DebtFinding] = []
        # TODO: td-7b164f — Add agent-native testing debt checks
        return findings
