"""Tests for work packet generation — grouping, ordering, phases."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)
from tech_debt_scanner.work_packets import WorkPacketGenerator


# ── Test Helpers ───────────────────────────────────────────────────────


def _cfg() -> ScannerConfig:
    return ScannerConfig.default()


def _f(
    file_path: str | None,
    title: str = "Test finding",
    severity: Severity = Severity.HIGH,
    effort: float = 5.0,
    annual_cost: float = 1000.0,
    subcategory: DebtSubcategory = DebtSubcategory.COMPLEXITY,
    fingerprints: bool = True,
    rule: str = "test-rule",
) -> DebtFinding:
    """Create a test DebtFinding."""
    f = DebtFinding(
        id=f"test-{abs(hash((file_path or '') + title + rule)) % 10000:04d}",
        category=DebtCategory.CODE,
        subcategory=subcategory,
        severity=severity,
        title=title,
        description="Test description",
        file_path=file_path,
        effort_hours=effort,
        annual_cost=annual_cost,
        rule=rule,
    )
    if fingerprints:
        from tech_debt_scanner.models import compute_fingerprint

        f.fingerprint = compute_fingerprint(
            scanner="test",
            rule=rule,
            subcategory=subcategory.value,
            file_path=file_path,
            symbol=title,
        )
    return f


# ── Basic Generation ───────────────────────────────────────────────────


def test_empty_findings():
    """No findings produces no packets."""
    gen = WorkPacketGenerator(_cfg())
    result = gen.generate([])
    assert len(result.packets) == 0


def test_single_finding_produces_packet():
    """A single finding produces one packet."""
    gen = WorkPacketGenerator(_cfg())
    findings = [_f("src/main.py")]
    result = gen.generate(findings)
    assert len(result.packets) == 1
    assert result.packets[0].total_effort_hours == 5.0


def test_group_by_file():
    """Findings in the same file are grouped into one packet."""
    gen = WorkPacketGenerator(_cfg())
    findings = [
        _f("src/main.py", title="Issue A"),
        _f("src/main.py", title="Issue B"),
        _f("src/main.py", title="Issue C"),
    ]
    result = gen.generate(findings)
    assert len(result.packets) == 1
    assert len(result.packets[0].finding_ids) == 3
    assert result.packets[0].total_effort_hours == 15.0


def test_separate_files_separate_packets():
    """Findings in different files produce separate packets."""
    gen = WorkPacketGenerator(_cfg())
    findings = [
        _f("src/a.py", title="A"),
        _f("src/b.py", title="B"),
    ]
    result = gen.generate(findings)
    assert len(result.packets) == 2


# ── Dependency Ordering ────────────────────────────────────────────────


def test_dependency_ordering():
    """Low-level files (utils) come before high-level (cli)."""
    gen = WorkPacketGenerator(_cfg())
    findings = [
        _f("tech_debt_scanner/cli.py", title="CLI issue"),
        _f("tech_debt_scanner/utils/file_utils.py", title="Utils issue"),
        _f("tech_debt_scanner/models.py", title="Models issue"),
    ]
    result = gen.generate(findings)
    # Order: utils (depth 0) → models (depth 1) → cli (depth 4)
    order = [Path(p.files[0]).name for p in result.packets]
    assert order.index("file_utils.py") < order.index("models.py")
    assert order.index("models.py") < order.index("cli.py")


def test_same_depth_sorted_by_cost():
    """Packets at same depth are sorted by annual cost descending."""
    gen = WorkPacketGenerator(_cfg())
    findings = [
        _f("tech_debt_scanner/reporters/console.py", title="Cheap", annual_cost=100.0),
        _f(
            "tech_debt_scanner/reporters/markdown.py",
            title="Expensive",
            annual_cost=5000.0,
        ),
    ]
    result = gen.generate(findings)
    assert result.packets[0].files[0].endswith("markdown.py")  # higher cost first


# ── Phase Assignment ───────────────────────────────────────────────────


def test_quick_win_phase():
    """Low-effort packets get quick_win phase."""
    config = _cfg()
    config.impact.quick_win.max_effort_hours = 8.0
    gen = WorkPacketGenerator(config)
    findings = [_f("src/a.py", effort=2.0)]
    result = gen.generate(findings)
    assert result.packets[0].phase == "quick_win"


def test_short_term_phase():
    """Medium-effort packets get short_term phase."""
    config = _cfg()
    config.impact.quick_win.max_effort_hours = 8.0
    config.impact.roadmap.short_term_max_effort = 80.0
    gen = WorkPacketGenerator(config)
    findings = [_f("src/a.py", effort=40.0)]
    result = gen.generate(findings)
    assert result.packets[0].phase == "short_term"


def test_long_term_phase():
    """High-effort packets get long_term phase."""
    config = _cfg()
    config.impact.roadmap.short_term_max_effort = 80.0
    gen = WorkPacketGenerator(config)
    findings = [_f("src/a.py", effort=200.0)]
    result = gen.generate(findings)
    assert result.packets[0].phase == "long_term"


# ── Packet Content ─────────────────────────────────────────────────────


def test_packet_has_agent_fields():
    """Packets include blast radius, behavior lock, tests, acceptance criteria."""
    gen = WorkPacketGenerator(_cfg())
    findings = [_f("src/main.py", severity=Severity.CRITICAL)]
    result = gen.generate(findings)
    p = result.packets[0]
    assert p.behavior_lock
    assert len(p.suggested_tests) > 0
    assert len(p.acceptance_criteria) > 0


def test_packet_includes_file_paths():
    """Packet files list contains the affected file paths."""
    gen = WorkPacketGenerator(_cfg())
    findings = [_f("src/sub/dir/main.py")]
    result = gen.generate(findings)
    assert "src/sub/dir/main.py" in result.packets[0].files


def test_merge_related_files():
    """Files in the same directory are merged into one packet (when >10 groups)."""
    gen = WorkPacketGenerator(_cfg())
    # Create many groups to trigger merging
    findings = []
    for i in range(15):
        findings.append(_f(f"src/module/file_{i}.py", title=f"Issue {i}"))
    result = gen.generate(findings)
    # All src/module/ files should be merged into one dir-level packet
    assert len(result.packets) == 1
    assert len(result.packets[0].finding_ids) == 15


def test_project_wide_findings_separate():
    """Project-wide findings (no file_path) stay in their own packet."""
    gen = WorkPacketGenerator(_cfg())
    findings = [
        _f(None, title="Project issue"),
        _f("src/a.py", title="File issue"),
    ]
    result = gen.generate(findings)
    assert len(result.packets) == 2


def test_project_wide_chunked_when_many_same_rule():
    """Project-wide findings cap at _PW_CHUNK_MAX per packet (same rule)."""
    gen = WorkPacketGenerator(_cfg())
    findings = [_f(None, title=f"Issue {i}", rule="dup-rule") for i in range(7)]
    result = gen.generate(findings)
    assert len(result.packets) == 2
    assert len(result.packets[0].finding_ids) == 5
    assert len(result.packets[1].finding_ids) == 2
    assert all(p.title.startswith("Address ") for p in result.packets)
    assert "project scope — dup-rule" in result.packets[0].title
    assert "[part 2]" in result.packets[1].title


def test_project_wide_split_by_detector_rule():
    """Different detector rules yield separate packets even without file paths."""
    gen = WorkPacketGenerator(_cfg())
    findings = [
        _f(None, title="Missing README", rule="missing-readme"),
        _f(None, title="No CI", rule="missing-ci"),
    ]
    result = gen.generate(findings)
    assert len(result.packets) == 2


def test_packet_title_uses_module_path():
    """Titles use actionable `Address … in …` wording with file/module focus."""
    gen = WorkPacketGenerator(_cfg())
    result = gen.generate([_f("tech_debt_scanner/cli.py", title="one")])
    assert result.packets[0].title.startswith("Address 1 findings in ")
    assert "cli.py" in result.packets[0].title


def test_advisory_findings_excluded():
    """Advisory (low-confidence) findings are excluded from packets."""
    gen = WorkPacketGenerator(_cfg())
    f = _f("src/a.py")
    f.confidence = 0.3  # Below advisory threshold
    result = gen.generate([f])
    assert len(result.packets) == 0


def test_priority_assignment():
    """Packets get sequential priority numbers."""
    gen = WorkPacketGenerator(_cfg())
    findings = [
        _f("src/a.py", title="A"),
        _f("src/b.py", title="B"),
        _f("src/c.py", title="C"),
    ]
    result = gen.generate(findings)
    priorities = [p.priority for p in result.packets]
    assert priorities == [1, 2, 3]


def test_work_packet_result_properties():
    """WorkPacketResult has correct phase segregation."""
    config = _cfg()
    config.impact.quick_win.max_effort_hours = 5.0
    config.impact.roadmap.short_term_max_effort = 50.0
    gen = WorkPacketGenerator(config)
    findings = [
        _f("src/a.py", effort=3.0),  # quick_win
        _f("src/b.py", effort=20.0),  # short_term
        _f("src/c.py", effort=100.0),  # long_term
    ]
    result = gen.generate(findings)
    assert len(result.quick_wins) == 1
    assert len(result.short_term) == 1
    assert len(result.long_term) == 1
    assert result.total_effort == 123.0
