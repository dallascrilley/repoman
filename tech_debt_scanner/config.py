"""Configuration management for the Tech Debt Scanner."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import textwrap
from typing import Any

import yaml


@dataclass
class ThresholdConfig:
    """Thresholds for debt detection."""

    @dataclass
    class Complexity:
        max_per_function: int = 10
        warn_per_function: int = 7
        max_per_file: int = 50
        nesting_depth_max: int = 3

    @dataclass
    class Size:
        max_function_lines: int = 50
        max_class_lines: int = 500
        max_file_lines: int = 1000
        max_methods_per_class: int = 20
        max_parameters_per_function: int = 5

    @dataclass
    class Duplication:
        min_block_lines: int = 6
        similarity_threshold: float = 0.85
        max_duplicate_instances: int = 3

    @dataclass
    class Dependencies:
        max_outdated_major: int = 0
        max_outdated_minor: int = 3
        critical_severity_days: int = 30

    @dataclass
    class Testing:
        min_coverage_pct: int = 80
        min_test_ratio: float = 1.0
        max_slow_test_ms: int = 1000

    @dataclass
    class Documentation:
        min_docstring_pct: int = 60
        min_readme_length: int = 500
        require_api_docs: bool = True
        require_contributing: bool = True
        require_architecture_docs: bool = True

    complexity: Complexity = field(default_factory=Complexity)
    size: Size = field(default_factory=Size)
    duplication: Duplication = field(default_factory=Duplication)
    dependencies: Dependencies = field(default_factory=Dependencies)
    testing: Testing = field(default_factory=Testing)
    documentation: Documentation = field(default_factory=Documentation)


@dataclass
class MicroRepoSeverityCapConfig:
    """Cap selected rule severities when the scanned corpus is tiny (td-191b4a).

    Helps micro-repos avoid outsized HIGH/CRITICAL noise from breadth heuristics
    (coverage / complexity) relative to codebase size.

    Applies when scanned file count ≤ max_files_inclusive, and optionally (when configured)
    when total lines scanned ≤ max_lines_inclusive.
    """

    enabled: bool = True
    max_files_inclusive: int = 40
    max_lines_inclusive: int | None = None  # None → do not gate on lines scanned
    ceiling_severity: str = (
        "medium"  # low | medium | high | critical — max allowed severity
    )
    capped_rules: tuple[str, ...] = (
        "missing-tests",
        "high-complexity",
        "complex-file",
        "long-method",
        "critical-coverage-gaps",
    )


@dataclass
class QuickWinConfig:
    """Thresholds for quick-win identification.

    A finding qualifies as a quick win when: effort is below max AND
    at least one of the impact signals (impact_score, annual_cost, ROI)
    crosses its threshold.
    """

    max_effort_hours: float = 8.0
    min_impact_score: float = 5.0
    max_roi_months: float = 1.0
    min_annual_cost: float = 10000.0


@dataclass
class RoadmapConfig:
    """Effort thresholds that segment findings into roadmap phases."""

    quick_win_max_effort: float = 8.0  # ≤ this → Quick Win bucket
    short_term_max_effort: float = 80.0  # ≤ this → Short-Term bucket
    # Everything above → Long-Term bucket


@dataclass
class PathScopeWeightingConfig:
    """How ``complexity_scope == test`` findings affect score and severity gates (td-490976).

    Modes:
    - ``default``: same weight as production (backward compatible).
    - ``lenient``: half severity weight toward score; test-path findings excluded
      from critical/high *counts* used for CI gates and letter-grade floors.
    - ``strict``: 1.25× severity weight toward score for test-path only; gate counts unchanged.
    """

    mode: str = "default"  # default | lenient | strict


@dataclass
class ImpactConfig:
    """Impact calculation parameters."""

    severity_weights: dict[str, int] = field(
        default_factory=lambda: {"critical": 100, "high": 50, "medium": 20, "low": 5}
    )
    developer_hourly_rate: float = 150.0
    frequency_multiplier: float = 1.5
    confidence_threshold: float = 0.6  # Findings below this are advisory-only
    quick_win: QuickWinConfig = field(default_factory=QuickWinConfig)
    roadmap: RoadmapConfig = field(default_factory=RoadmapConfig)
    # Git lookback for per-file churn used in cost estimates (td-85fc6e)
    churn_window_months: int = 12
    test_path_weighting: PathScopeWeightingConfig = field(
        default_factory=PathScopeWeightingConfig
    )
    micro_repo_severity_caps: MicroRepoSeverityCapConfig = field(
        default_factory=MicroRepoSeverityCapConfig
    )


@dataclass
class GatesConfig:
    """CI/CD quality gates."""

    max_debt_score: int = 700
    max_critical_items: int = 3
    max_high_items: int = 10
    block_new_duplication: bool = True


@dataclass
class RulePacksConfig:
    """Opt-in language/framework rule pack configuration."""

    enabled: list[str] = field(default_factory=list)
    advisory_only: list[str] = field(default_factory=list)
    fail_on_unknown: bool = False


@dataclass
class PortfolioConfig:
    """Cross-repo portfolio scoring normalization configuration."""

    enabled: bool = False
    strategy: str = "hybrid_v1"
    min_repos: int = 3
    advisory_only: bool = True


@dataclass
class ScanQualityConfig:
    """Scan signal quality thresholds and heuristics."""

    coverage_medium_pct: int = 60
    coverage_low_pct: int = 30
    min_candidate_files_for_coverage: int = 10


@dataclass
class ScannerConfig:
    """Master configuration for the tech debt scanner."""

    # Target configuration
    project_root: Path = field(default_factory=Path.cwd)
    allow_full_project_root: bool = False
    include_dirs: list[str] = field(default_factory=lambda: ["src", "lib", "app"])
    exclude_dirs: list[str] = field(
        default_factory=lambda: [
            "node_modules",
            "vendor",
            "__pycache__",
            ".git",
            "dist",
            "build",
            ".venv",
            "venv",
            "target",
            ".next",
            "coverage",
            "migrations",
            # Agent / hub caches and copied skill trees (e.g. ~/.hub/artifacts)
            "artifacts",
            ".cache",
        ]
    )
    include_extensions: list[str] = field(
        default_factory=lambda: [
            ".py",
            ".js",
            ".ts",
            ".tsx",
            ".jsx",
            ".java",
            ".rb",
            ".go",
            ".rs",
            ".swift",
            ".kt",
            ".cs",
            ".php",
            ".cpp",
            ".c",
            ".h",
            ".vue",
            ".svelte",
        ]
    )

    # Scanner toggles
    scanners_enabled: dict[str, bool] = field(
        default_factory=lambda: {
            "code_debt": True,
            "architecture_debt": True,
            "testing_debt": True,
            "documentation_debt": True,
            "infrastructure_debt": True,
            "agent_native_debt": True,
        }
    )

    # Thresholds
    thresholds: ThresholdConfig = field(default_factory=ThresholdConfig)

    # Impact calculation
    impact: ImpactConfig = field(default_factory=ImpactConfig)

    # Language/framework rule packs
    rule_packs: RulePacksConfig = field(default_factory=RulePacksConfig)

    # Portfolio normalization
    portfolio: PortfolioConfig = field(default_factory=PortfolioConfig)
    scan_quality: ScanQualityConfig = field(default_factory=ScanQualityConfig)

    # Low-signal policy: skip broad file-confidence cap for power users (--trust-low-signal-findings).
    trust_low_signal_findings: bool = False

    # Reporting
    output_dir: str = "tech_debt_reports"
    output_formats: list[str] = field(
        default_factory=lambda: ["console", "json", "markdown"]
    )
    # Rich console: full per-phase roadmap item tables (--verbose); default is summary + top-N preview.
    console_verbose: bool = False
    # Optional LLM polish pass for human-facing prose + severity-mismatch
    # filtering. Off by default. Provider determines required env vars:
    #   openrouter → OPENROUTER_API_KEY (no SDK)
    #   gemini     → GOOGLE_API_KEY / GEMINI_API_KEY + google-genai
    llm_polish_enabled: bool = False
    llm_polish_provider: str = "openrouter"
    # Empty string ⇒ provider chooses its current cheap Flash default.
    llm_polish_model: str = ""
    # NDJSON finding records: add composite primary_location (path:line) when enabled.
    ndjson_primary_location: bool = False
    issue_targets: list[str] = field(default_factory=list)
    history_enabled: bool = True
    history_file: str = "debt_history.json"
    trend_window_months: int = 6

    # Precommit mode
    precommit_mode: bool = False
    precommit_scope: str = "staged"  # staged, unstaged, all

    # Suppressions
    suppressions_enabled: bool = True
    suppressions_file: str = ".tds-suppressions.json"
    suppressions_behavior: str = "omit"  # omit or downgrade
    suppressions_default_expiry_days: int | None = None
    suppressions_enable_inline: bool = True
    show_suppressed: bool = False

    # Gates
    gates: GatesConfig = field(default_factory=GatesConfig)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "ScannerConfig":
        """Load configuration from a YAML file."""
        with open(path) as f:
            data = yaml.safe_load(f) or {}

        config = cls()

        # Parse target section
        if "target" in data:
            t = data["target"]
            if "allow_full_project_root" in t:
                config.allow_full_project_root = bool(t["allow_full_project_root"])
            if "include_dirs" in t:
                config.include_dirs = t["include_dirs"]
            if "exclude_dirs" in t:
                config.exclude_dirs = t["exclude_dirs"]
            if "include_extensions" in t:
                config.include_extensions = t["include_extensions"]

        # Parse scanner toggles
        if "scanners" in data:
            for key, val in data["scanners"].items():
                if key in config.scanners_enabled:
                    config.scanners_enabled[key] = val.get("enabled", True)

        # Parse thresholds
        if "thresholds" in data:
            th = data["thresholds"]
            _deep_update_dataclass(config.thresholds, th)

        # Parse impact
        if "impact" in data:
            imp = data["impact"]
            if "severity_weights" in imp:
                config.impact.severity_weights = imp["severity_weights"]
            if "developer_hourly_rate" in imp:
                config.impact.developer_hourly_rate = imp["developer_hourly_rate"]
            if "frequency_multiplier" in imp:
                config.impact.frequency_multiplier = imp["frequency_multiplier"]
            if "quick_win" in imp:
                _deep_update_dataclass(config.impact.quick_win, imp["quick_win"])
            if "confidence_threshold" in imp:
                config.impact.confidence_threshold = imp["confidence_threshold"]
            if "roadmap" in imp:
                _deep_update_dataclass(config.impact.roadmap, imp["roadmap"])
            if "test_path_weighting" in imp:
                _deep_update_dataclass(
                    config.impact.test_path_weighting, imp["test_path_weighting"]
                )
            if "micro_repo_severity_caps" in imp:
                mr_in = imp["micro_repo_severity_caps"]
                if isinstance(mr_in, dict):
                    mr = dict(mr_in)
                    if "capped_rules" in mr and isinstance(mr["capped_rules"], list):
                        mr["capped_rules"] = tuple(str(x) for x in mr["capped_rules"])
                    _deep_update_dataclass(
                        config.impact.micro_repo_severity_caps,
                        mr,
                    )

        # Parse opt-in rule packs
        if "rule_packs" in data:
            _deep_update_dataclass(config.rule_packs, data["rule_packs"])

        # Parse portfolio normalization
        if "portfolio" in data:
            _deep_update_dataclass(config.portfolio, data["portfolio"])
        if "scan_quality" in data:
            _deep_update_dataclass(config.scan_quality, data["scan_quality"])
        if "trust_low_signal_findings" in data:
            config.trust_low_signal_findings = bool(data["trust_low_signal_findings"])

        # Parse reporting
        if "reporting" in data:
            rep = data["reporting"]
            if "output_dir" in rep:
                config.output_dir = rep["output_dir"]
            if "formats" in rep:
                config.output_formats = rep["formats"]
            if "history" in rep:
                config.history_enabled = rep["history"].get("enabled", True)
                config.history_file = rep["history"].get("file", config.history_file)
            if "trend" in rep:
                config.trend_window_months = rep["trend"].get(
                    "window_months", config.trend_window_months
                )
            if "console_verbose" in rep:
                config.console_verbose = bool(rep["console_verbose"])
            if "ndjson_primary_location" in rep:
                config.ndjson_primary_location = bool(rep["ndjson_primary_location"])

        # Parse suppressions
        if "suppressions" in data:
            sup = data["suppressions"]
            if "enabled" in sup:
                config.suppressions_enabled = sup["enabled"]
            if "file" in sup:
                config.suppressions_file = sup["file"]
            if "behavior" in sup:
                config.suppressions_behavior = sup["behavior"]
            if "default_expiry_days" in sup:
                config.suppressions_default_expiry_days = sup["default_expiry_days"]
            if "enable_inline" in sup:
                config.suppressions_enable_inline = sup["enable_inline"]

        # Parse gates
        if "gates" in data:
            g = data["gates"]
            _deep_update_dataclass(config.gates, g)

        return config

    @classmethod
    def default(cls) -> "ScannerConfig":
        """Return the default configuration."""
        return cls()


def infer_suggested_exclude_dir_hints(root: Path | str) -> list[str]:
    """Top-level directories worth excluding if present — not already in default exclude_dirs."""

    defaults_lc = {d.lower() for d in ScannerConfig.default().exclude_dirs}
    markers = (
        "Pods",
        "Carthage",
        ".gradle",
        ".tox",
        "htmlcov",
        ".pytest_cache",
        "bower_components",
        ".mypy_cache",
        ".nuget",
        "nimcache",
    )
    r = Path(root).resolve()
    out: list[str] = []
    for name in sorted(markers):
        if name.lower() in defaults_lc:
            continue
        if (r / name).is_dir():
            out.append(name)
    return out


def infer_recommended_include_dirs(root: Path | str) -> list[str]:
    """Best-effort include_dirs for repos without YAML (used by ``--init-config``)."""
    from tech_debt_scanner.utils.file_utils import (
        SKIP_PYTHON_SRC_ROOT_NAMES,
        WORKSPACE_MARKER_FILES,
        _distribution_dir_aliases,
        _read_pyproject_distribution_name,
    )

    r = Path(root).resolve()
    picks: list[str] = []

    if (r / "go.mod").exists():
        for name in ("cmd", "internal", "pkg"):
            if (r / name).is_dir():
                picks.append(name)

    if (r / "Cargo.toml").is_file() and (r / "crates").is_dir():
        picks.append("crates")

    if list(r.glob("*.xcodeproj")) or (r / "Package.swift").is_file():
        for child in sorted(p for p in r.iterdir() if p.is_dir()):
            ln = child.name.lower()
            if ln in SKIP_PYTHON_SRC_ROOT_NAMES or child.suffix == ".xcodeproj":
                continue
            try:
                found = False
                seen = 0
                for fp in child.rglob("*.swift"):
                    seen += 1
                    if seen > 500:
                        break
                    if fp.is_file():
                        found = True
                        break
            except OSError:
                continue
            if found:
                picks.append(child.name)

    if (r / "pyproject.toml").is_file() or any(
        (r / fname).exists() for fname in ("setup.py", "setup.cfg")
    ):
        alias_set: set[str] = set()
        pp = r / "pyproject.toml"
        if pp.is_file():
            dn = _read_pyproject_distribution_name(pp)
            if dn:
                alias_set.update(_distribution_dir_aliases(dn))
        subdirs = [p.name for p in r.iterdir() if p.is_dir()]
        pkg_like = sorted(
            d
            for d in subdirs
            if d.lower() not in SKIP_PYTHON_SRC_ROOT_NAMES
            and (((r / d / "__init__.py").is_file()) or (d.lower() in alias_set))
        )
        picks.extend(pkg_like[:6])
        for extra_name in ("tests", "test"):
            cand = extra_name if extra_name in subdirs else None
            if cand and cand not in picks:
                picks.append(cand)

    if any((r / m).is_file() for m in WORKSPACE_MARKER_FILES):
        for name in ("apps", "packages", "services", "libs", "modules"):
            if (r / name).is_dir():
                picks.append(name)

    if not picks and (r / "src").is_dir():
        picks.append("src")

    if not picks:
        return ["src", "lib", "app"]

    # Stable unique order preserving first occurrence
    seen: set[str] = set()
    unique: list[str] = []
    for d in picks:
        if d not in seen and d.strip():
            seen.add(d)
            unique.append(d)
    return unique[:12]


def format_init_config_yaml(project_root: Path | str | None = None) -> str:
    """YAML fragment with ``target.include_dirs`` for pasting into config.yaml."""
    root = Path(project_root).resolve() if project_root else Path.cwd()
    inc = infer_recommended_include_dirs(root)
    dumped = yaml.dump(inc, default_flow_style=False, allow_unicode=True).strip()
    lines_inc = textwrap.indent(dumped, "    ") if dumped else ""
    lines = (
        "# Paste under your tech-debt-scan config.yaml (merge with existing keys).\n"
    )
    lines += "target:\n"
    lines += "  include_dirs:\n"
    lines += lines_inc + "\n" if lines_inc else "    []\n"
    excludes = infer_suggested_exclude_dir_hints(root)
    if excludes:
        lines += "  # Suggested exclude_dirs entries (directories found under project root;\n"
        lines += "  # merge with existing target.exclude_dirs and dedupe):\n"
        for name in excludes:
            lines += f"  #   - {name}\n"
    lines += "# trust_low_signal_findings: false  # optional CLI / YAML knob\n"
    return lines


def _deep_update_dataclass(dc: Any, data: dict) -> None:
    """Recursively update a dataclass from a nested dictionary."""
    for key, value in data.items():
        if hasattr(dc, key):
            existing = getattr(dc, key)
            if isinstance(value, dict) and hasattr(existing, "__dataclass_fields__"):
                _deep_update_dataclass(existing, value)
            else:
                setattr(dc, key, value)
