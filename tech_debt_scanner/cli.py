"""CLI entry point for the Tech Debt Scanner."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tech_debt_scanner.analyzers.impact import (
    effective_severity_gate_counts,
    normalize_test_path_weighting_mode,
)
from tech_debt_scanner.config import ScannerConfig, format_init_config_yaml
from tech_debt_scanner.core import TechDebtScanner
from tech_debt_scanner.report_differ import ReportDiffer
from tech_debt_scanner.utils.file_utils import FileCollector
from tech_debt_scanner.suppressions import SuppressionManager


def merge_exclude_dirs(base: list[str], extra: list[str] | None) -> list[str]:
    """Append CLI ``--exclude-dirs`` entries after config, deduplicating by first occurrence."""
    if not extra:
        return list(base)
    seen: set[str] = set()
    merged: list[str] = []
    for d in list(base) + list(extra):
        if d not in seen:
            seen.add(d)
            merged.append(d)
    return merged


def main() -> None:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="tech-debt-scan",
        description="Comprehensive technical debt analysis and remediation planning tool.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  tech-debt-scan                          Scan current directory with defaults
  tech-debt-scan --verbose                Rich console with full phased roadmap item tables
  tech-debt-scan --project-root ./myapp   Scan a specific project
  tech-debt-scan --config my-config.yaml  Use a custom configuration
  tech-debt-scan --ci                     Run in CI mode with YAML quality gates
  tech-debt-scan --format ndjson --ndjson-primary-location   NDJSON with primary_location hints
  tech-debt-scan --include-dirs src app   Scan specific directories
  tech-debt-scan --exclude-dirs artifacts .cache   Extra dirs to skip (merged with config)
        """,
    )

    parser.add_argument(
        "--project-root",
        "-r",
        type=Path,
        default=Path.cwd(),
        help="Root directory of the project to scan (default: current directory)",
    )
    parser.add_argument(
        "--config",
        "-c",
        type=Path,
        help="Path to YAML configuration file",
    )
    parser.add_argument(
        "--format",
        "-f",
        choices=[
            "console",
            "json",
            "markdown",
            "html",
            "ndjson",
            "pr-review",
            "github-issues",
        ],
        action="append",
        dest="formats",
        help="Output format(s). Can be specified multiple times.",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=Path,
        default=Path("tech_debt_reports"),
        help="Directory for report output files (default: tech_debt_reports)",
    )
    parser.add_argument(
        "--include-dirs",
        "-i",
        nargs="+",
        default=None,
        help="Directories to scan (overrides config)",
    )
    parser.add_argument(
        "--exclude-dirs",
        "-x",
        nargs="+",
        default=None,
        metavar="DIR",
        help=(
            "Extra directory name segments to exclude anywhere under the scan "
            "(merged after config defaults; same rules as target.exclude_dirs in YAML)"
        ),
    )
    parser.add_argument(
        "--allow-full-project-root",
        action="store_true",
        help=(
            "Allow scanning the entire project root even when discovery sees many top-level dirs "
            "(opt-in escape hatch for workspaces misclassified as huge monorepos). "
            "Also available as target.allow_full_project_root in YAML."
        ),
    )
    parser.add_argument(
        "--doctor-collect",
        action="store_true",
        help=(
            "Preview file collection only: print scanned file count + collection_notes, then exit. "
            "Respects include_dirs/extensions, pre-commit scope, same as a real scan collection."
        ),
    )
    parser.add_argument(
        "--ci",
        action="store_true",
        help=(
            "Run in CI mode — evaluate YAML gates (score + severity counts) after the scan "
            "(does NOT fail on scan_quality/low-signal unless --fail-on-low-signal)."
        ),
    )
    parser.add_argument(
        "--fail-on-critical",
        action="store_true",
        help=(
            "Exit with error if any critical findings remain (after test-path weighting). "
            "Not evaluated when --ci is set; use gates.max_critical_items for CI."
        ),
    )
    parser.add_argument(
        "--test-path-weighting",
        choices=["default", "lenient", "strict"],
        default=None,
        help=(
            "Override impact.test_path_weighting.mode: how test-scoped complexity "
            "findings affect score and CI severity gate counts (default|lenient|strict)"
        ),
    )
    parser.add_argument(
        "--fail-on-low-signal",
        action="store_true",
        help=(
            "Exit with error after reporting when scan_quality is low "
            "(e.g. zero files scanned). Runs before gates; --ci alone does not trigger "
            "this branch — pass both flags together to fail noisy CI pipelines on bad scope."
        ),
    )
    parser.add_argument(
        "--trust-low-signal-findings",
        action="store_true",
        help=(
            "When scan_quality is LOW, keep full confidence on file-backed findings "
            "(default: cap them advisory). Mirrors YAML ``trust_low_signal_findings``."
        ),
    )
    parser.add_argument(
        "--init-config",
        action="store_true",
        help=(
            "Probe project markers (Go, SPM/Xcode Swift, Python, …) and print a YAML "
            "snippet with suggested target.include_dirs; then exit (no scan)."
        ),
    )
    parser.add_argument(
        "--write-init-config",
        type=Path,
        metavar="FILE",
        help="With --init-config: write snippet to FILE instead of stdout.",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="Disable historical trend tracking",
    )
    # Baseline flags (td-c6a111)
    baseline_group = parser.add_mutually_exclusive_group()
    baseline_group.add_argument(
        "--baseline",
        action="store_true",
        help="Compare scan against baseline — only new findings are violations in CI",
    )
    baseline_group.add_argument(
        "--baseline-create",
        action="store_true",
        help="Create a new baseline from the current scan findings",
    )
    baseline_group.add_argument(
        "--baseline-update",
        action="store_true",
        help="Update the baseline: add new findings, auto-resolve removed ones",
    )
    baseline_group.add_argument(
        "--baseline-prune",
        action="store_true",
        help="Remove stale baseline entries no longer present in scans",
    )
    parser.add_argument(
        "--precommit",
        action="store_true",
        help=(
            "Pre-commit mode: scan only changed/staged files, "
            "skip history, output compact JSON/NDJSON"
        ),
    )
    parser.add_argument(
        "--precommit-scope",
        choices=["staged", "unstaged", "all"],
        default="staged",
        help="Which changed files to scan in precommit mode (default: staged)",
    )
    parser.add_argument(
        "--explain",
        metavar="FINDING_ID",
        help="Print detailed evidence, remediation, risk, and verification for one finding",
    )
    parser.add_argument(
        "--issue-target",
        action="append",
        dest="issue_targets",
        help=(
            "Finding ID or fingerprint to export when using GitHub issue packets. "
            "May be repeated. If provided without --format, defaults to github-issues."
        ),
    )
    parser.add_argument(
        "--pr-review",
        action="store_true",
        help=(
            "PR review mode: scan changed files, diff against baseline, "
            "and output a concise Markdown comment for GitHub"
        ),
    )
    parser.add_argument(
        "--llm-polish",
        action="store_true",
        help=(
            "Polish finding prose (titles, remediation) AND flag severity / "
            "impact mismatches before human-facing console / Markdown / HTML "
            "render. Bogus findings are hidden and logged to "
            "debt_report_<ts>.llm_filtered.jsonl. Raw findings remain intact "
            "in JSON / NDJSON outputs. Default: off."
        ),
    )
    parser.add_argument(
        "--llm-provider",
        choices=["openrouter", "gemini"],
        default="openrouter",
        help=(
            "LLM provider for --llm-polish (default: openrouter). "
            "openrouter → OPENROUTER_API_KEY, no extra deps. "
            "gemini → GOOGLE_API_KEY / GEMINI_API_KEY + google-genai SDK."
        ),
    )
    parser.add_argument(
        "--llm-model",
        default=None,
        help=(
            "LLM model id for --llm-polish. Defaults to the provider's "
            "current cheap Flash variant (openrouter: google/gemini-2.5-flash; "
            "gemini-direct: gemini-3.1-flash)."
        ),
    )
    parser.add_argument(
        "--show-suppressed",
        action="store_true",
        help="Include suppressed findings in reports (normally hidden)",
    )
    parser.add_argument(
        "--suppress",
        metavar="FINGERPRINT",
        help="Suppress a finding by fingerprint (use with --reason and --owner)",
    )
    parser.add_argument(
        "--unsuppress",
        metavar="FINGERPRINT",
        help="Remove a suppression by fingerprint",
    )
    parser.add_argument(
        "--suppressions-file",
        type=Path,
        help="Path to suppressions JSON file (default: .tds-suppressions.json)",
    )
    parser.add_argument(
        "--reason",
        help="Reason for suppression (used with --suppress)",
    )
    parser.add_argument(
        "--owner",
        help="Owner of the suppression (used with --suppress)",
    )
    parser.add_argument(
        "--expiry",
        help="Expiry date for suppression, ISO8601 (used with --suppress)",
    )
    parser.add_argument(
        "--ndjson-primary-location",
        action="store_true",
        help=(
            "NDJSON finding lines include composite primary_location "
            "(repo-relative path:line when known)."
        ),
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help=(
            "Verbose Rich console: print full phased remediation roadmap tables "
            "(every item per phase). Default shows aggregates plus a short top-N preview "
            "per phase."
        ),
    )
    parser.add_argument(
        "--diff",
        "-d",
        nargs=2,
        metavar=("REPORT_A", "REPORT_B"),
        help="Compare two JSON reports and show the classified diff",
    )
    parser.add_argument(
        "--version",
        "-v",
        action="version",
        version="tech-debt-scanner v1.0.0",
    )

    args = parser.parse_args()

    if args.init_config:
        snippet = format_init_config_yaml(args.project_root)
        if args.write_init_config:
            args.write_init_config.parent.mkdir(parents=True, exist_ok=True)
            args.write_init_config.write_text(snippet, encoding="utf-8")
            print(f"Wrote init-config snippet to {args.write_init_config}")
        else:
            print(snippet.rstrip("\n"))
        sys.exit(0)

    # Load configuration
    if args.config:
        config = ScannerConfig.from_yaml(args.config)
    else:
        # Try default config.yaml in project root
        default_config = args.project_root / "config.yaml"
        if default_config.exists():
            config = ScannerConfig.from_yaml(default_config)
        else:
            config = ScannerConfig.default()

    # Apply CLI overrides
    config.project_root = args.project_root.resolve()
    if args.allow_full_project_root:
        config.allow_full_project_root = True
    if args.include_dirs:
        config.include_dirs = args.include_dirs
    if args.exclude_dirs:
        config.exclude_dirs = merge_exclude_dirs(config.exclude_dirs, args.exclude_dirs)
    if args.output_dir:
        config.output_dir = str(args.output_dir)
    if args.formats:
        config.output_formats = args.formats
    if args.issue_targets:
        config.issue_targets = args.issue_targets
        if not args.formats:
            config.output_formats = ["github-issues"]
    if getattr(args, "llm_polish", False):
        config.llm_polish_enabled = True
    if getattr(args, "llm_provider", None):
        config.llm_polish_provider = args.llm_provider
    if getattr(args, "llm_model", None):
        config.llm_polish_model = args.llm_model
    if args.test_path_weighting:
        config.impact.test_path_weighting.mode = args.test_path_weighting
    if args.trust_low_signal_findings:
        config.trust_low_signal_findings = True
    if args.verbose:
        config.console_verbose = True
    if args.ndjson_primary_location:
        config.ndjson_primary_location = True
    if args.no_history:
        config.history_enabled = False
    if args.precommit:
        config.precommit_mode = True
        config.precommit_scope = args.precommit_scope
        config.history_enabled = False
        if not args.formats:
            # Default precommit output to ndjson for agent consumption
            config.output_formats = ["ndjson"]
    if args.suppressions_file:
        config.suppressions_file = str(args.suppressions_file)
    if args.show_suppressed:
        config.show_suppressed = True
    if args.pr_review:
        config.precommit_mode = True
        config.precommit_scope = "all"
        config.history_enabled = False
        if not args.formats:
            config.output_formats = ["pr-review"]

    # Handle --explain (scan then lookup one finding)
    if args.explain:
        scanner = TechDebtScanner(config)
        try:
            result = scanner.run()
        except Exception as e:
            print(f"Error during scan: {e}", file=sys.stderr)
            sys.exit(1)

        target = args.explain
        finding = None
        for f in result.findings:
            if f.id == target or f.fingerprint == target:
                finding = f
                break

        if finding is None:
            # Also check suppressed findings
            for f in result.suppressed_findings:
                if f.id == target or f.fingerprint == target:
                    finding = f
                    break

        if finding is None:
            print(f"Finding not found: {target}")
            print(
                "Run a full scan to see available findings and their IDs/fingerprints."
            )
            sys.exit(1)

        _print_explanation(finding, result)
        sys.exit(0)

    # Handle suppression management commands (no scan needed)
    if args.suppress:
        mgr = SuppressionManager(config.project_root, config, args.suppressions_file)
        entry = mgr.add(
            args.suppress,
            reason=args.reason or "",
            owner=args.owner or "",
            expiry=args.expiry,
        )
        print(f"Suppressed: {entry.fingerprint}")
        if entry.reason:
            print(f"  Reason: {entry.reason}")
        if entry.owner:
            print(f"  Owner: {entry.owner}")
        if entry.expiry:
            print(f"  Expires: {entry.expiry}")
        sys.exit(0)

    if args.unsuppress:
        mgr = SuppressionManager(config.project_root, config, args.suppressions_file)
        if mgr.remove(args.unsuppress):
            print(f"Removed suppression: {args.unsuppress}")
        else:
            print(f"Suppression not found: {args.unsuppress}")
        sys.exit(0)

    # Handle --diff mode (no scan needed)
    if args.diff:
        _run_diff(args.diff[0], args.diff[1], args.formats or ["console"])
        sys.exit(0)

    if args.doctor_collect:
        fc = FileCollector(config)
        if config.precommit_mode:
            gathered = fc.collect_changed(scope=config.precommit_scope)
        else:
            gathered = fc.collect()
        print(f"doctor-collect: {len(gathered)} file(s)")
        for note in fc.collection_notes:
            print(f"  note: {note}")
        if gathered:
            show = gathered[:40]
            for p in show:
                try:
                    rel = p.resolve().relative_to(config.project_root)
                except ValueError:
                    rel = p
                print(f"  - {rel}")
            if len(gathered) > 40:
                print(f"  ... {len(gathered) - 40} more")
        sys.exit(0)

    # Run the scan
    scanner = TechDebtScanner(config)

    # Determine baseline mode from CLI flags
    baseline_mode = None
    if args.baseline or args.pr_review:
        baseline_mode = "diff"
    elif args.baseline_create:
        baseline_mode = "create"
    elif args.baseline_update:
        baseline_mode = "update"
    elif args.baseline_prune:
        baseline_mode = "prune"

    try:
        result = scanner.run(baseline_mode=baseline_mode)
    except KeyboardInterrupt:
        print("\nScan interrupted.")
        sys.exit(130)
    except Exception as e:
        print(f"Error during scan: {e}", file=sys.stderr)
        sys.exit(1)

    # Generate reports
    scanner.report(result)

    if args.fail_on_low_signal and result.scan_quality == "low":
        print("\n❌ Low-signal scan detected.")
        for reason in result.scan_quality_reasons:
            print(f"   - {reason}")
        sys.exit(1)

    # CI mode — check gates
    if args.ci:
        passed, failures = scanner.check_gates(result)
        if not passed:
            print("\n❌ Quality gates FAILED:")
            for failure in failures:
                print(f"   - {failure}")
            sys.exit(1)
        else:
            print("\n✅ All quality gates passed.")
            sys.exit(0)

    if args.fail_on_critical:
        tw = normalize_test_path_weighting_mode(config.impact.test_path_weighting.mode)
        eff_crit, _ = effective_severity_gate_counts(result.findings, tw)
        if eff_crit > 0:
            print(
                f"\n❌ {eff_crit} critical findings detected (after test-path weighting)."
            )
            sys.exit(1)

    sys.exit(0)


def _print_explanation(finding, result) -> None:
    """Print detailed explanation for a single finding."""
    print("=" * 60)
    print("  FINDING EXPLANATION")
    print("=" * 60)
    print()
    print(f"  ID:          {finding.id}")
    print(f"  Fingerprint: {finding.fingerprint}")
    print(f"  Title:       {finding.title}")
    print(f"  Severity:    {finding.severity.value.upper()}")
    print(f"  Category:    {finding.category.value}")
    print(f"  Subcategory: {finding.subcategory.value}")
    print(f"  Rule:        {finding.rule}")
    if finding.file_path:
        loc = f"{finding.file_path}:{finding.line_start or ''}"
        print(f"  Location:    {loc}")
    print()
    print("  Description:")
    print(f"    {finding.description}")
    print()

    if finding.evidence:
        print("  Evidence:")
        for ev in finding.evidence:
            print(f"    • {ev}")
        print()

    if finding.metrics:
        print("  Metrics:")
        for key, val in finding.metrics.items():
            print(f"    • {key}: {val}")
        print()

    if finding.code_snippet:
        print("  Code Context:")
        for line in finding.code_snippet.split("\n"):
            print(f"    {line}")
        print()

    print("  Impact & Cost:")
    print(f"    Impact Score:   {finding.impact_score:.1f}")
    print(f"    Annual Cost:    ${finding.annual_cost:,.0f}")
    basis = getattr(finding, "cost_basis", None) or "severity_heuristic"
    basis_note = {
        "churn_evidence": "git commit churn in scan window (see evidence)",
        "severity_heuristic": "severity-tier default (no / weak churn signal)",
        "manual_estimate": "estimated_waste_hours_per_month in metrics",
    }.get(basis, basis)
    print(f"    Cost basis:     {basis} — {basis_note}")
    est = getattr(finding, "estimated_annual_cost", None)
    if est is not None and abs(float(est) - float(finding.annual_cost)) > 0.01:
        print(f"    Est. annual $:  ${float(est):,.0f}")
    print(f"    Effort:         {finding.effort_hours:.1f} hours")
    print(f"    ROI:            {finding.roi_months:.1f} months")
    print(
        f"    Confidence:     {finding.confidence:.0%} ({finding.confidence_label}); "
        f"tier {finding.confidence_tier}"
    )
    print()

    if finding.suggested_changes:
        print("  Suggested Changes:")
        for s in finding.suggested_changes:
            print(
                f"    • [{s['action'].upper()}] lines {s['target_lines']} → {s['new_name']}()"
            )
            print(f"      {s['rationale']}")
        print()

    if finding.remediation:
        print("  Remediation:")
        for line in finding.remediation.split("\n"):
            print(f"    {line}")
        print()

    print("  Verification Steps:")
    print("    1. Re-run the scanner after applying the fix")
    print("    2. Confirm the finding no longer appears in the report")
    print("    3. Run existing tests to ensure no regressions")
    if finding.file_path:
        print(f"    4. Review {finding.file_path} for similar patterns")
    print()

    print("  Suppress (if false positive):")
    print(f"    tech-debt-scan --suppress {finding.fingerprint}")
    print("      --reason 'Why this is acceptable'")
    print()


def _run_diff(path_a: str, path_b: str, formats: list[str]) -> None:
    """Run a report diff and output in requested formats."""
    import json

    differ = ReportDiffer()
    result = differ.diff_files(path_a, path_b)

    summary = result.to_dict()["summary"]

    if "console" in formats:
        print("=" * 60)
        print("  REPORT DIFF")
        print(f"  A: {result.report_a_timestamp} ({result.report_a_project})")
        print(f"  B: {result.report_b_timestamp} ({result.report_b_project})")
        print("=" * 60)
        print()
        print(f"  {'Category':<15} {'Count':>6}")
        print(f"  {'-' * 22}")
        print(f"  {'New':<15} {summary['new']:>6}")
        print(f"  {'Resolved':<15} {summary['resolved']:>6}")
        print(f"  {'Worsened':<15} {summary['worsened']:>6}")
        print(f"  {'Improved':<15} {summary['improved']:>6}")
        print(f"  {'Unchanged':<15} {summary['unchanged']:>6}")
        print(f"  {'-' * 22}")
        print(f"  {'Total Changes':<15} {summary['total_changes']:>6}")
        print()

        if result.new_findings:
            print("  🆕 NEW FINDINGS:")
            for f in result.new_findings[:10]:
                sev = f.get("severity", "")
                print(f"    [{sev}] {f.get('title', '')[:70]}")
            if len(result.new_findings) > 10:
                print(f"    ... and {len(result.new_findings) - 10} more")
            print()

        if result.worsened_findings:
            print("  📈 WORSENED:")
            for f in result.worsened_findings[:5]:
                print(f"    [{f.get('severity', '')}] {f.get('title', '')[:70]}")
            print()

        if result.improved_findings:
            print("  📉 IMPROVED:")
            for f in result.improved_findings[:5]:
                print(f"    [{f.get('severity', '')}] {f.get('title', '')[:70]}")
            print()

        if result.resolved_findings:
            print("  ✅ RESOLVED:")
            for f in result.resolved_findings[:5]:
                print(f"    [{f.get('severity', '')}] {f.get('title', '')[:70]}")
            print()

    if "json" in formats:
        output = result.to_dict()
        print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
