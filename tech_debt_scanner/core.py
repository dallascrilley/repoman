"""Core orchestrator — coordinates all scanners, analyzers, and reporters."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from tech_debt_scanner.analyzers.forecast import ForecastAnalyzer
from tech_debt_scanner.analyzers.impact import (
    ImpactAnalyzer,
    effective_severity_gate_counts,
    normalize_test_path_weighting_mode,
)
from tech_debt_scanner.baseline import BaselineManager
from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.dedupe import (
    deduplicate_findings_by_fingerprint,
    deduplicate_project_scope_by_rule_title,
)
from tech_debt_scanner.models import ScanResult
from tech_debt_scanner.suppressions import SuppressionManager
from tech_debt_scanner.reporters.console import ConsoleReporter
from tech_debt_scanner.reporters.console_display import (
    append_complexity_scope_skew_scan_note,
)
from tech_debt_scanner.reporters.github_issue_packets import (
    GitHubIssuePacketsReporter,
)
from tech_debt_scanner.reporters.html import HTMLReporter
from tech_debt_scanner.reporters.json_reporter import JSONReporter
from tech_debt_scanner.reporters.markdown import MarkdownReporter
from tech_debt_scanner.reporters.ndjson_reporter import NDJSONReporter
from tech_debt_scanner.reporters.pr_review import PRReviewReporter
from tech_debt_scanner.scanners.agent_native_debt import AgentNativeDebtScanner
from tech_debt_scanner.scanners.architecture_debt import ArchitectureDebtScanner
from tech_debt_scanner.scanners.code_debt import CodeDebtScanner
from tech_debt_scanner.scanners.documentation_debt import DocumentationDebtScanner
from tech_debt_scanner.scanners.infrastructure_debt import InfrastructureDebtScanner
from tech_debt_scanner.scanners.testing_debt import TestingDebtScanner
from tech_debt_scanner.utils.file_utils import (
    FileCollector,
    build_scan_scope_banner,
    collection_notes_indicate_inferred_scope,
    format_include_dirs_hint,
    read_file_lines,
)
from tech_debt_scanner.work_packets import WorkPacketGenerator


class TechDebtScanner:
    """Main orchestrator for the technical debt scanning pipeline.

    Coordinates:
    1. File collection
    2. Scanners (code, architecture, testing, documentation, infrastructure)
    3. Impact analysis and prioritization
    4. Reporting (console, JSON, Markdown)
    5. Historical trend tracking
    """

    def __init__(self, config: ScannerConfig | None = None):
        self.config = config or ScannerConfig.default()

        # Initialize scanners
        self._scanners = []
        if self.config.scanners_enabled.get("code_debt", True):
            self._scanners.append(CodeDebtScanner(self.config))
        if self.config.scanners_enabled.get("architecture_debt", True):
            self._scanners.append(ArchitectureDebtScanner(self.config))
        if self.config.scanners_enabled.get("testing_debt", True):
            self._scanners.append(TestingDebtScanner(self.config))
        if self.config.scanners_enabled.get("documentation_debt", True):
            self._scanners.append(DocumentationDebtScanner(self.config))
        if self.config.scanners_enabled.get("infrastructure_debt", True):
            self._scanners.append(InfrastructureDebtScanner(self.config))
        if self.config.scanners_enabled.get("agent_native_debt", True):
            self._scanners.append(AgentNativeDebtScanner(self.config))

        # Analyzers
        self.analyzer = ImpactAnalyzer(self.config)
        self.forecast_analyzer = ForecastAnalyzer(self.config)

        # Optional LLM polisher (gated; constructed lazily to avoid SDK import
        # when feature is off and to keep failure modes localized).
        self._polisher = self._build_polisher()

        # Reporters
        self.console_reporter = ConsoleReporter(
            verbose_roadmap=self.config.console_verbose,
            polisher=self._polisher,
        )
        self.github_issue_packets_reporter = GitHubIssuePacketsReporter()
        self.json_reporter = JSONReporter()
        self.markdown_reporter = MarkdownReporter()
        self.html_reporter = HTMLReporter()
        self.ndjson_reporter = NDJSONReporter()
        self.pr_review_reporter = PRReviewReporter()

    def _build_polisher(self):
        """Construct an LLM polisher when enabled and a key is available.

        Returns ``None`` when the feature is off or prerequisites are missing
        (no API key, SDK not installed); reporters then render raw prose.
        """
        if not getattr(self.config, "llm_polish_enabled", False):
            return None
        import os

        from tech_debt_scanner.polishers.cache import PolishCache

        provider = (
            getattr(self.config, "llm_polish_provider", "openrouter") or "openrouter"
        ).lower()
        cache_path = Path(self.config.output_dir) / ".llm_polish_cache.jsonl"

        if provider == "openrouter":
            api_key = os.environ.get("OPENROUTER_API_KEY")
            if not api_key:
                print(
                    "  ⚠️ --llm-polish (openrouter) requested but "
                    "OPENROUTER_API_KEY is not set; skipping polish."
                )
                return None
            from tech_debt_scanner.polishers.openrouter import (
                DEFAULT_MODEL_ID as OR_DEFAULT,
                OpenRouterPolisher,
            )

            polisher = OpenRouterPolisher(
                model_id=self.config.llm_polish_model or OR_DEFAULT,
                api_key=api_key,
                cache=PolishCache(cache_path),
            )
        elif provider == "gemini":
            api_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get(
                "GEMINI_API_KEY"
            )
            if not api_key:
                print(
                    "  ⚠️ --llm-polish (gemini) requested but GOOGLE_API_KEY / "
                    "GEMINI_API_KEY is not set; skipping polish."
                )
                return None
            from tech_debt_scanner.polishers.gemini import (
                DEFAULT_MODEL_ID as GEMINI_DEFAULT,
                GeminiPolisher,
            )

            polisher = GeminiPolisher(
                model_id=self.config.llm_polish_model or GEMINI_DEFAULT,
                cache=PolishCache(cache_path),
            )
        else:
            print(f"  ⚠️ unknown --llm-provider {provider!r}; skipping polish.")
            return None

        # Warn when no human reporter is enabled to consume polished output.
        human_formats = {"console", "markdown", "html"}
        if not human_formats.intersection(self.config.output_formats):
            print(
                "  ⚠️ --llm-polish has no visible effect for formats "
                f"{self.config.output_formats} — polished prose only renders "
                "in console / markdown / html. Bogus-filter sidecar still "
                "writes if any findings get flagged."
            )
        return polisher

    def run(self, baseline_mode: str | None = None) -> ScanResult:
        """Execute the full tech debt scanning pipeline.

        Args:
            baseline_mode: One of None (default scan), "diff" (compare
                against baseline), "create" (create baseline from current
                scan), or "update" (add current findings to baseline).

        Returns:
            A populated ScanResult with all findings, scores, and recommendations.
        """
        start_time = time.time()

        # Determine project name
        project_name = self.config.project_root.name

        result = ScanResult(project_name=project_name)
        result.project_root = self.config.project_root
        if getattr(self.config.portfolio, "enabled", False):
            result.scan_notes.append(
                "Portfolio normalization config is reserved for future multi-repo reporting and does not affect this single-repo scan."
            )

        # Step 1: Collect files
        collector = FileCollector(self.config)
        if self.config.precommit_mode:
            files = collector.collect_changed(scope=self.config.precommit_scope)
        else:
            files = collector.collect()
        result.scan_notes.extend(collector.collection_notes)
        result.total_files_scanned = len(files)
        result.candidate_source_files = max(
            collector.candidate_source_files_count, result.total_files_scanned
        )
        if result.candidate_source_files > 0:
            result.source_coverage_pct = (
                result.total_files_scanned / result.candidate_source_files
            ) * 100.0
        if result.total_files_scanned == 0:
            result.scan_notes.append(
                "Zero files were scanned. Results may be low-signal until include_dirs/include_extensions match real source paths."
            )
            if collector.suggested_include_dirs:
                result.scan_notes.append(
                    "Suggested scope fix: "
                    + format_include_dirs_hint(list(collector.suggested_include_dirs))
                )

        inferred_scope_used = collection_notes_indicate_inferred_scope(
            collector.collection_notes
        )
        coverage_low = self.config.scan_quality.coverage_low_pct
        coverage_medium = self.config.scan_quality.coverage_medium_pct
        min_candidates = self.config.scan_quality.min_candidate_files_for_coverage
        coverage_reason = None
        if result.candidate_source_files >= min_candidates:
            if result.source_coverage_pct < coverage_low:
                coverage_reason = (
                    f"Low source coverage: scanned {result.total_files_scanned}/"
                    f"{result.candidate_source_files} files "
                    f"({result.source_coverage_pct:.1f}%)."
                )
            elif result.source_coverage_pct < coverage_medium:
                coverage_reason = (
                    f"Partial source coverage: scanned {result.total_files_scanned}/"
                    f"{result.candidate_source_files} files "
                    f"({result.source_coverage_pct:.1f}%)."
                )

        if result.total_files_scanned == 0:
            result.scan_quality = "low"
            result.scan_quality_reasons = [
                "No files were scanned under current include_dirs/include_extensions."
            ]
        elif coverage_reason and result.source_coverage_pct < coverage_low:
            result.scan_quality = "low"
            result.scan_quality_reasons = [coverage_reason]
            if inferred_scope_used:
                result.scan_quality_reasons.append(
                    "Configured include_dirs had no matches; scan used inferred "
                    "or discovered source directories."
                )
        elif inferred_scope_used:
            result.scan_quality = "medium"
            result.scan_quality_reasons = [
                "Configured include_dirs had no matches; scan used inferred "
                "or discovered source directories."
            ]
            if coverage_reason:
                result.scan_quality_reasons.append(coverage_reason)
        elif coverage_reason:
            result.scan_quality = "medium"
            result.scan_quality_reasons = [coverage_reason]
        else:
            result.scan_quality = "high"
            result.scan_quality_reasons = [
                "Configured include_dirs matched source files directly."
            ]

        # Step 2: Count total lines
        total_lines = 0
        for fp in files:
            lines = read_file_lines(fp)
            total_lines += len(lines)
        result.total_lines_scanned = total_lines

        # Step 3: Run scanners (skip when scope is empty — repo-wide heuristic noise TD-7f231a)
        if len(files) == 0:
            result.scan_notes.append(
                "**Scope:** No matching source files under target.include_dirs / "
                "include_extensions; skipped all file-based scanners. "
                "Fix scope to obtain per-file detectors; gates and scores reflect **no "
                "scanner-produced findings** for this pass."
            )
        else:
            for scanner in self._scanners:
                try:
                    findings = scanner.scan(files)
                    result.findings.extend(findings)
                except Exception as e:
                    # Log but continue — one failing scanner shouldn't block the pipeline
                    import sys

                    print(
                        f"Warning: scanner '{scanner.name}' failed: {e}",
                        file=sys.stderr,
                    )

        # Step 3a: Dedupe fingerprints, then collapse project-wide heuristic dupes (td-900cce)
        deduped, dup_n = deduplicate_findings_by_fingerprint(result.findings)
        proj_deduped, proj_n = deduplicate_project_scope_by_rule_title(deduped)
        result.findings = proj_deduped
        result.duplicates_consolidated = dup_n + proj_n
        self._apply_confidence_tiers(result)

        # Step 3b: Apply suppressions (td-f7eb39)
        if self.config.suppressions_enabled:
            sup_mgr = SuppressionManager(
                self.config.project_root,
                self.config,
            )
            active_findings, result.suppressions = sup_mgr.apply(result.findings, files)
            # Track suppressed findings for optional display
            suppressed_fps = {s.fingerprint for s in result.suppressions.active}
            result.suppressed_findings = [
                f for f in result.findings if f.fingerprint in suppressed_fps
            ]
            result.findings = active_findings
            result.suppressed_count = result.suppressions.total_suppressed
            result.expired_suppressions = result.suppressions.expired

        append_complexity_scope_skew_scan_note(result)

        # Step 4: Load historical data (skip in precommit for speed)
        if self.config.history_enabled and not self.config.precommit_mode:
            result.history = self._load_history()
            if result.history:
                latest = result.history[-1]
                result.score.previous_score = latest.get("score", {}).get("total")
                pass  # Delta will be set after score calculation

        # Step 5: Impact analysis
        self.analyzer.analyze(result)

        # Step 5b: Generate work packets (td-c3dc78) — skip in precommit for speed
        if not self.config.precommit_mode:
            packet_gen = WorkPacketGenerator(self.config)
            result.work_packets = packet_gen.generate(result.findings)

        # Step 6: Calculate delta if history exists
        if result.score_status == "not_applicable":
            result.score.delta = 0
        elif result.score.previous_score is not None:
            result.score.delta = result.score.total - result.score.previous_score

        # Step 7: Trend projection & forecast (skip in precommit for speed)
        if result.history and not self.config.precommit_mode:
            result.trend_projection = self.forecast_analyzer.analyze(result).to_dict()

        # Step 8: Save history (skip in precommit for speed)
        if self.config.history_enabled and not self.config.precommit_mode:
            self._save_history(result)

        # Step 8b: Baseline operations (td-c6a111)
        if baseline_mode:
            result = self._handle_baseline(result, baseline_mode)

        # Step 9: Record duration
        result.scan_duration_seconds = round(time.time() - start_time, 2)

        result.scan_scope_banner = build_scan_scope_banner(result)

        return result

    def _apply_confidence_tiers(self, result: ScanResult) -> None:
        """Adjust broad heuristic findings when scan signal is weak.

        Detector families that infer repository-wide capability from sparse file
        presence checks are downgraded to advisory confidence in low-signal runs.
        """
        if self.config.trust_low_signal_findings:
            return
        if result.scan_quality != "low":
            return

        repo_wide_hint_rules = frozenset(
            {
                "no-monitoring",
                "no-dep-updates",
                "no-ci",
                "no-deploy",
                "docker-no-orch",
                "missing-contributing",
                "missing-readme",
                "missing-env-example",
                "missing-agent-context",
                "missing-agent-instructions",
            }
        )

        advisory_msg_repo = "Downgraded in low-signal scan: repo-wide presence heuristic requires broader source coverage."
        advisory_msg_file = "Downgraded in low-signal scan: file-backed detector unreliable under narrow or partial corpus."

        repo_downgraded = 0
        file_downgraded = 0

        # Pass 1 — explicit repo-capability detectors
        for finding in result.findings:
            rid = finding.rule.strip() if isinstance(finding.rule, str) else ""
            if rid not in repo_wide_hint_rules:
                continue
            finding.confidence = min(finding.confidence, 0.55)
            if advisory_msg_repo not in finding.evidence:
                finding.evidence.append(advisory_msg_repo)
            repo_downgraded += 1

        # Pass 2 — all file-backed findings (non-empty file_path)
        for finding in result.findings:
            fp = finding.file_path
            if fp is None or not str(fp).strip():
                continue
            rid = finding.rule.strip() if isinstance(finding.rule, str) else ""
            if rid in repo_wide_hint_rules:
                continue
            if finding.confidence <= 0.55:
                continue
            finding.confidence = min(finding.confidence, 0.55)
            if advisory_msg_file not in finding.evidence:
                finding.evidence.append(advisory_msg_file)
            file_downgraded += 1

        touched = repo_downgraded + file_downgraded
        if touched:
            result.scan_notes.append(
                "Low-signal confidence tiering: downgraded "
                f"{repo_downgraded + file_downgraded} finding(s) to advisory confidence "
                f"(repo-wide heuristics: {repo_downgraded}, file-backed: {file_downgraded}). "
                "Rerun with corrected include_dirs or pass --trust-low-signal-findings to skip this cap."
            )
            result.scan_quality_reasons.append(
                "File-backed findings capped to advisory confidence because scan_quality is LOW."
            )

    def report(self, result: ScanResult, formats: list[str] | None = None) -> None:
        """Generate reports in the requested formats.

        Args:
            result: The scan result to report.
            formats: List of output formats (console, json, markdown).
                     Defaults to the config's output_formats.
        """
        formats = formats or self.config.output_formats
        output_dir = self._resolve_output_dir()
        output_dir.mkdir(parents=True, exist_ok=True)

        timestamp = result.scan_timestamp.replace(":", "-").replace("T", "_")[:19]

        # Run LLM polish + bogus-filter pass once (before any reporter) so all
        # human formats see the same polished prose and filtered fingerprints.
        # Machine reporters (json, ndjson) run on the raw result FIRST; human
        # reporters run after apply_filter_view strips bogus findings.
        machine_formats = {"json", "ndjson"}
        polish_applied = False
        if self._polisher is not None:
            from tech_debt_scanner.polishers.orchestrator import polish_and_filter

            sidecar = output_dir / f"debt_report_{timestamp}.llm_filtered.jsonl"
            polished, filtered = polish_and_filter(
                result, self._polisher, sidecar_path=sidecar
            )
            polish_applied = True
            if filtered:
                print(
                    f"  🪄 LLM polish: {polished} finding(s) tightened, "
                    f"{filtered} flagged bogus → {sidecar}"
                )
            elif polished:
                print(f"  🪄 LLM polish: {polished} finding(s) tightened")

        # Order pass 1: machine formats see RAW findings (filter set lives in
        # llm_filtered_fingerprints — they can render it if they want).
        ordered_machine = [f for f in formats if f in machine_formats]
        ordered_human = [f for f in formats if f not in machine_formats]

        for fmt in ordered_machine:
            self._emit_format(fmt, result, output_dir, timestamp)

        if polish_applied:
            from tech_debt_scanner.polishers.orchestrator import apply_filter_view

            apply_filter_view(result)

        for fmt in ordered_human:
            self._emit_format(fmt, result, output_dir, timestamp)

    def _emit_format(
        self,
        fmt: str,
        result: ScanResult,
        output_dir: Path,
        timestamp: str,
    ) -> None:
        """Render one output format. Extracted so the polish + filter pass
        between machine and human formats stays readable."""
        if fmt == "console":
            self.console_reporter.report(result)
        elif fmt == "json":
            json_path = output_dir / f"debt_report_{timestamp}.json"
            self.json_reporter.report(result, json_path)
            print(f"  📄 JSON report saved to: {json_path}")
        elif fmt == "markdown":
            md_path = output_dir / f"debt_report_{timestamp}.md"
            self.markdown_reporter.report(result, md_path)
            print(f"  📝 Markdown report saved to: {md_path}")
        elif fmt == "html":
            html_path = output_dir / f"debt_report_{timestamp}.html"
            self.html_reporter.report(result, html_path)
            print(f"  🌐 HTML report saved to: {html_path}")
        elif fmt == "ndjson":
            ndjson_path = output_dir / f"debt_report_{timestamp}.ndjson"
            self.ndjson_reporter.report(
                result,
                ndjson_path,
                primary_location=self.config.ndjson_primary_location,
            )
            print(f"  📄 NDJSON report saved to: {ndjson_path}")
        elif fmt == "pr-review":
            comment = self.pr_review_reporter.report(result)
            print(comment)
        elif fmt == "github-issues":
            packet_path = output_dir / f"debt_report_{timestamp}.issues.md"
            self.github_issue_packets_reporter.report(
                result,
                packet_path,
                issue_targets=self.config.issue_targets,
            )
            print(f"  📝 GitHub issue packets saved to: {packet_path}")

    def check_gates(self, result: ScanResult) -> tuple[bool, list[str]]:
        """Check if the result passes configured quality gates.

        Returns:
            (passed, failures) — True if all gates pass, plus list of failure messages.
        """
        gates = self.config.gates
        failures: list[str] = []

        if result.score_status == "not_applicable":
            failures.append(
                "Debt score not assessed: zero source files were scanned "
                "(fix include_dirs/include_extensions)."
            )

        elif result.score.total < gates.max_debt_score:
            failures.append(
                f"Debt score {result.score.total} below threshold {gates.max_debt_score}"
            )

        tw = normalize_test_path_weighting_mode(
            self.config.impact.test_path_weighting.mode
        )
        eff_crit, eff_high = effective_severity_gate_counts(result.findings, tw)

        if eff_crit > gates.max_critical_items:
            failures.append(
                f"Critical items {eff_crit} exceed max {gates.max_critical_items}"
            )

        if eff_high > gates.max_high_items:
            failures.append(f"High items {eff_high} exceed max {gates.max_high_items}")

        return len(failures) == 0, failures

    def _load_history(self) -> list[dict[str, Any]]:
        """Load historical scan data for trend analysis."""
        history_path = self._resolve_history_path()
        if not history_path.exists():
            return []

        try:
            data = json.loads(history_path.read_text())
            return data if isinstance(data, list) else [data]
        except Exception:
            return []

    def _save_history(self, result: ScanResult) -> None:
        """Save the current scan result to the history file."""
        history_path = self._resolve_history_path()
        history_path.parent.mkdir(parents=True, exist_ok=True)

        history = self._load_history()

        entry = {
            "timestamp": result.scan_timestamp,
            "project": result.project_name,
            "score": (
                {
                    "total": None,
                    "grade": "NA",
                    "categories": {},
                    "score_status": "not_applicable",
                }
                if result.score_status == "not_applicable"
                else {
                    "total": result.score.total,
                    "grade": result.score.grade,
                    "categories": result.score.categories,
                    "score_status": "applicable",
                }
            ),
            "counts": {
                "total": result.total_findings,
                "critical": result.critical_count,
                "high": result.high_count,
                "medium": result.medium_count,
                "low": result.low_count,
            },
            "files_scanned": result.total_files_scanned,
            "lines_scanned": result.total_lines_scanned,
            "duration_seconds": result.scan_duration_seconds,
        }

        history.append(entry)

        # Keep only entries from the configured window
        from datetime import datetime, timedelta

        cutoff = datetime.now() - timedelta(days=self.config.trend_window_months * 30)
        filtered = [
            h for h in history if datetime.fromisoformat(h["timestamp"]) > cutoff
        ]
        history[:] = filtered

        history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")

    def _resolve_output_dir(self) -> Path:
        """Resolve output_dir relative to project_root unless already absolute."""
        output_dir = Path(self.config.output_dir)
        if output_dir.is_absolute():
            return output_dir
        return self.config.project_root / output_dir

    def _resolve_history_path(self) -> Path:
        """Resolve history file path relative to the resolved output directory."""
        history_file = Path(self.config.history_file)
        if history_file.is_absolute():
            return history_file
        return self._resolve_output_dir() / history_file

    def _handle_baseline(self, result: ScanResult, mode: str) -> ScanResult:
        """Handle baseline operations: diff, create, or update.

        Args:
            result: The current scan result.
            mode: "diff", "create", or "update".

        Returns:
            The scan result with baseline_diff populated (for "diff" mode).
        """
        import sys

        mgr = BaselineManager(self.config.project_root)
        scanner_version = "1.0.0"  # TODO: read from package metadata

        if mode == "create":
            baseline = mgr.create(
                result.findings,
                result.project_name,
                scanner_version,
            )
            print(
                f"Baseline created: {mgr._path} ({baseline.total_accepted} findings accepted)",
                file=sys.stderr,
            )
            return result

        elif mode == "update":
            baseline = mgr.update(result.findings, scanner_version)
            print(
                f"Baseline updated: {mgr._path} ({baseline.total_accepted} accepted)",
                file=sys.stderr,
            )
            return result

        elif mode == "diff":
            diff = mgr.diff(result.findings, scanner_version)
            result.baseline_diff = diff

            if not mgr.exists:
                print(
                    "No baseline found. Run --baseline-create first to establish a baseline.",
                    file=sys.stderr,
                )

            # Print diff summary to stderr
            if diff.new_count > 0:
                print(
                    f"Baseline diff: {diff.new_count} new, "
                    f"{len(diff.resolved_findings)} resolved, "
                    f"{len(diff.matched_findings)} matched, "
                    f"{len(diff.version_changed_entries)} version-changed",
                    file=sys.stderr,
                )

            # In CI mode, findings are filtered to only new ones
            # This ensures existing debt doesn't block CI
            result.findings = diff.new_findings

            # Recalculate score for new-only findings
            self.analyzer.analyze(result)

            return result

        elif mode == "prune":
            if not mgr.exists:
                print("No baseline found to prune.", file=sys.stderr)
                return result
            scanned_fps = {f.fingerprint for f in result.findings}
            pruned = mgr.prune(scanned_fps)
            print(
                f"Baseline pruned: {pruned} stale entries removed from {mgr._path}",
                file=sys.stderr,
            )
            return result

        else:
            print(f"Unknown baseline mode: {mode}", file=sys.stderr)
            return result
