"""CLI entry point for the Tech Debt Scanner."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner


def main() -> None:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="tech-debt-scan",
        description="Comprehensive technical debt analysis and remediation planning tool.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  tech-debt-scan                          Scan current directory with defaults
  tech-debt-scan --project-root ./myapp   Scan a specific project
  tech-debt-scan --config my-config.yaml  Use a custom configuration
  tech-debt-scan --ci --fail-on-critical  Run in CI mode with gates
  tech-debt-scan --format json            Output only JSON
  tech-debt-scan --include-dirs src app   Scan specific directories
        """,
    )

    parser.add_argument(
        "--project-root", "-r",
        type=Path,
        default=Path.cwd(),
        help="Root directory of the project to scan (default: current directory)",
    )
    parser.add_argument(
        "--config", "-c",
        type=Path,
        help="Path to YAML configuration file",
    )
    parser.add_argument(
        "--format", "-f",
        choices=["console", "json", "markdown"],
        action="append",
        dest="formats",
        help="Output format(s). Can be specified multiple times.",
    )
    parser.add_argument(
        "--output-dir", "-o",
        type=Path,
        default=Path("tech_debt_reports"),
        help="Directory for report output files (default: tech_debt_reports)",
    )
    parser.add_argument(
        "--include-dirs", "-i",
        nargs="+",
        default=None,
        help="Directories to scan (overrides config)",
    )
    parser.add_argument(
        "--ci",
        action="store_true",
        help="Run in CI mode — check quality gates and exit with non-zero on failure",
    )
    parser.add_argument(
        "--fail-on-critical",
        action="store_true",
        help="Exit with error if any critical findings are detected",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="Disable historical trend tracking",
    )
    parser.add_argument(
        "--version", "-v",
        action="version",
        version="tech-debt-scanner v1.0.0",
    )

    args = parser.parse_args()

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
    if args.include_dirs:
        config.include_dirs = args.include_dirs
    if args.output_dir:
        config.output_dir = str(args.output_dir)
    if args.formats:
        config.output_formats = args.formats
    if args.no_history:
        config.history_enabled = False

    # Run the scan
    scanner = TechDebtScanner(config)

    try:
        result = scanner.run()
    except KeyboardInterrupt:
        print("\nScan interrupted.")
        sys.exit(130)
    except Exception as e:
        print(f"Error during scan: {e}", file=sys.stderr)
        sys.exit(1)

    # Generate reports
    scanner.report(result)

    # CI mode — check gates
    if args.ci:
        passed, failures = scanner.check_gates(result)
        if not passed:
            print(f"\n❌ Quality gates FAILED:")
            for failure in failures:
                print(f"   - {failure}")
            sys.exit(1)
        else:
            print(f"\n✅ All quality gates passed.")
            sys.exit(0)

    if args.fail_on_critical and result.critical_count > 0:
        print(f"\n❌ {result.critical_count} critical findings detected.")
        sys.exit(1)

    sys.exit(0)


if __name__ == "__main__":
    main()
