"""CLI tests for low-signal scan gating."""

from __future__ import annotations

from unittest.mock import patch


def test_cli_fail_on_low_signal_exits_nonzero() -> None:
    from tech_debt_scanner.cli import main

    with patch("tech_debt_scanner.cli.TechDebtScanner") as mock_scanner_cls:
        result = mock_scanner_cls.return_value.run.return_value
        result.scan_quality = "low"
        result.scan_quality_reasons = ["No files were scanned."]
        result.critical_count = 0

        with patch("sys.argv", ["tds", "--fail-on-low-signal"]):
            with patch.object(mock_scanner_cls.return_value, "report"):
                try:
                    main()
                except SystemExit as exc:
                    assert exc.code == 1


def test_cli_ci_with_fail_on_low_signal_exits_on_low_before_gates() -> None:
    from tech_debt_scanner.cli import main

    with patch("tech_debt_scanner.cli.TechDebtScanner") as mock_scanner_cls:
        result = mock_scanner_cls.return_value.run.return_value
        result.scan_quality = "low"
        result.scan_quality_reasons = ["Low coverage."]
        result.critical_count = 0

        with patch("sys.argv", ["tds", "--ci", "--fail-on-low-signal"]):
            with patch.object(mock_scanner_cls.return_value, "report"):
                with patch.object(
                    mock_scanner_cls.return_value, "check_gates"
                ) as gates:
                    try:
                        main()
                    except SystemExit as exc:
                        assert exc.code == 1
                    gates.assert_not_called()


def test_cli_fail_on_low_signal_allows_non_low_quality() -> None:
    from tech_debt_scanner.cli import main

    with patch("tech_debt_scanner.cli.TechDebtScanner") as mock_scanner_cls:
        result = mock_scanner_cls.return_value.run.return_value
        result.scan_quality = "medium"
        result.scan_quality_reasons = ["Scan used inferred roots."]
        result.critical_count = 0

        with patch("sys.argv", ["tds", "--fail-on-low-signal"]):
            with patch.object(mock_scanner_cls.return_value, "report"):
                try:
                    main()
                except SystemExit as exc:
                    assert exc.code == 0
