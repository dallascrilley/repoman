"""Infrastructure Debt Scanner — CI/CD, deployment, monitoring gaps."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from repoman.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)
from repoman.scanners.base import BaseScanner

if TYPE_CHECKING:
    pass


# Options that take no value. Any other option consumes the word after it, so
# `npm --registry test run build` does not read as `npm test`.
_COMMON_BOOLEAN_OPTIONS: tuple[str, ...] = (
    "--silent",
    "-s",
    "--quiet",
    "-q",
    "--verbose",
    "--color",
    "--offline",
    "--prefer-offline",
    "--frozen-lockfile",
    "--if-present",
    "--force",
    "--json",
    r"--no-[\w-]+",
)
_PACKAGE_MANAGER_BOOLEAN_OPTIONS: dict[str, tuple[str, ...]] = {
    "npm": (
        "--workspaces",
        "-ws",
        "--include-workspace-root",
        "--ignore-scripts",
        "--foreground-scripts",
        "--legacy-peer-deps",
        "-f",
    ),
    "pnpm": (
        "--recursive",
        "-r",
        "--workspace-root",
        "-w",
        "--parallel",
        "--stream",
        "--sequential",
        "--aggregate-output",
        "--bail",
    ),
    "yarn": ("--immutable",),
    "bun": ("--bun", "--watch", "--hot"),
}


def _package_manager_test_pattern(
    manager: str, boolean_options: tuple[str, ...]
) -> str:
    """Match a test script run, with any CLI options before the script name."""
    # Workflow content is untrusted: every alternative below must stay mutually
    # exclusive, or a failing match backtracks exponentially.
    word = r"""(?:"[^"]*"|'[^']*'|[^\s"'])+"""
    boolean = rf"(?:{'|'.join(_COMMON_BOOLEAN_OPTIONS + boolean_options)})(?=\s)"
    name = r"-[\w.-]+"
    option = (
        rf"(?:{boolean}"
        rf"|{name}=(?:{word})?"
        rf"|(?!{boolean}){name}(?:\s+(?!-){word}|(?=\s+-)))"
    )
    return rf"\b{manager}\s+(?:{option}\s+)*(?:run\s+)?test\b"


_PACKAGE_MANAGER_TEST_PATTERNS: tuple[str, ...] = tuple(
    _package_manager_test_pattern(manager, boolean_options)
    for manager, boolean_options in _PACKAGE_MANAGER_BOOLEAN_OPTIONS.items()
)


class InfrastructureDebtScanner(BaseScanner):
    """Scans for infrastructure-related debt: CI/CD, deployment, monitoring."""

    name = "infrastructure_debt"
    category = "infrastructure"
    _TEST_PATTERNS: tuple[str, ...] = (
        r"\bpytest\b",
        *_PACKAGE_MANAGER_TEST_PATTERNS,
        r"\bcargo\s+test\b",
        r"\bgo\s+test\b",
        r"\brspec\b",
        r"\bjest\b",
        r"\bmocha\b",
        r"\bvitest\b",
        r"\bplaywright\s+test\b",
    )
    _LINT_PATTERNS: tuple[str, ...] = (
        r"\bruff\b",
        r"\bflake8\b",
        r"\bpylint\b",
        r"\beslint\b",
        r"\bprettier\b",
        r"\bclippy\b",
        r"\bgolangci-lint\b",
        r"\bbiome\s+(?:check|lint)\b",
    )
    _PROBE_NAME_PATTERNS: tuple[str, ...] = (
        "uptime",
        "probe",
        "ping",
        "heartbeat",
        "smoke",
        "health-check",
        "healthcheck",
    )
    _PROBE_COMMAND_PATTERNS: tuple[str, ...] = (
        "curl ",
        "wget ",
        "httpie ",
        "healthcheck",
        "/health",
        "/status",
    )
    _DEPLOY_NAME_PATTERNS: tuple[str, ...] = (
        "deploy",
        "dokploy",
        "publish-image",
        "ship",
        "rollout",
    )
    _DEPLOY_COMMAND_PATTERNS: tuple[str, ...] = (
        "dokploy",
        "fly deploy",
        "vercel deploy",
        "netlify deploy",
        "heroku",
        "docker/build-push-action",
        "docker push",
        "gh release",
        "kubectl apply",
        "helm upgrade",
        "rsync ",
        "scp ",
        "ssh ",
    )
    _CI_ACTIVITY_PATTERNS: tuple[str, ...] = (
        " pnpm build",
        " npm run build",
        " yarn build",
        " cargo build",
        " go build",
        "gradle build",
        " xcodebuild",
        " compile",
        " webpack",
        " vite build",
    )

    def scan(self, files: list[Path]) -> list[DebtFinding]:
        findings: list[DebtFinding] = []

        # 1. CI/CD pipeline analysis
        findings.extend(self._scan_ci_cd())

        # 2. Deployment analysis
        findings.extend(self._scan_deployment())

        # 3. Monitoring and observability
        findings.extend(self._scan_monitoring())

        # 4. Security and configuration
        findings.extend(self._scan_security_config())

        return findings

    # ── CI/CD Analysis ────────────────────────────────────────────────

    def _scan_ci_cd(self) -> list[DebtFinding]:
        """Check for presence and quality of CI/CD configuration."""
        findings: list[DebtFinding] = []
        root = self.config.project_root

        ci_indicators = {
            "github_actions": root / ".github" / "workflows",
            "gitlab_ci": root / ".gitlab-ci.yml",
            "jenkins": root / "Jenkinsfile",
            "circleci": root / ".circleci",
            "travis": root / ".travis.yml",
            "azure": root / "azure-pipelines.yml",
            "drone": root / ".drone.yml",
            "bitbucket": root / "bitbucket-pipelines.yml",
        }

        found_ci = []
        for name, path in ci_indicators.items():
            if path.exists():
                if path.is_dir():
                    # Count workflow files
                    workflow_files = list(path.glob("*.yml")) + list(
                        path.glob("*.yaml")
                    )
                    if workflow_files:
                        found_ci.append((name, len(workflow_files)))
                else:
                    found_ci.append((name, 1))

        if not found_ci:
            findings.append(
                self._make_finding(
                    category=DebtCategory.INFRASTRUCTURE,
                    subcategory=DebtSubcategory.CI_CD,
                    severity=Severity.HIGH,
                    title="No CI/CD pipeline detected",
                    description=(
                        "No CI/CD configuration files found (GitHub Actions, GitLab CI, "
                        "Jenkins, CircleCI, etc.). Without CI/CD, every build, test, and "
                        "deployment is manual and error-prone."
                    ),
                    metrics={"ci_systems_found": 0},
                    remediation=(
                        "Set up a CI/CD pipeline that: runs tests on every push, "
                        "checks code style, runs security scans, and automates deployments."
                    ),
                    effort_hours=8.0,
                    rule="no-ci",
                )
            )
        else:
            # Check if CI includes testing
            for name, count in found_ci:
                if name == "github_actions":
                    findings.extend(
                        self._check_github_actions(root / ".github" / "workflows")
                    )

        return findings

    def _check_github_actions(self, workflows_dir: Path) -> list[DebtFinding]:
        """Check GitHub Actions workflows for best practices."""
        findings: list[DebtFinding] = []

        for wf_file in workflows_dir.glob("*.yml"):
            try:
                content = wf_file.read_text()
            except Exception:
                continue

            is_non_ci_workflow = self._is_non_ci_workflow(wf_file, content)

            # Check if tests are run in CI
            has_test = self._matches_any(content, self._TEST_PATTERNS)

            if not is_non_ci_workflow and not has_test:
                findings.append(
                    self._make_finding(
                        category=DebtCategory.INFRASTRUCTURE,
                        subcategory=DebtSubcategory.CI_CD,
                        severity=Severity.MEDIUM,
                        title=f"CI workflow without tests: {wf_file.name}",
                        description=(
                            f"The workflow '{wf_file.name}' does not appear to run any tests. "
                            f"CI should include automated testing as a minimum quality gate."
                        ),
                        file_path=str(wf_file),
                        metrics={},
                        remediation="Add a test step to the CI workflow.",
                        effort_hours=1.0,
                        rule="ci-no-tests",
                    )
                )

            # Check for linting/formatting
            has_lint = self._matches_any(content, self._LINT_PATTERNS)
            if not is_non_ci_workflow and not has_lint:
                findings.append(
                    self._make_finding(
                        category=DebtCategory.INFRASTRUCTURE,
                        subcategory=DebtSubcategory.CI_CD,
                        severity=Severity.LOW,
                        title=f"CI workflow without linting: {wf_file.name}",
                        description=(
                            f"The workflow '{wf_file.name}' doesn't include code linting. "
                            f"Automated style checks prevent style drift."
                        ),
                        file_path=str(wf_file),
                        metrics={},
                        remediation="Add a linting step to the CI workflow.",
                        effort_hours=0.5,
                        rule="ci-no-lint",
                    )
                )

        return findings

    @classmethod
    def _matches_any(cls, content: str, patterns: tuple[str, ...]) -> bool:
        """Return True when any detection regex matches the workflow content."""
        return any(re.search(pattern, content, re.IGNORECASE) for pattern in patterns)

    @classmethod
    def _is_non_ci_workflow(cls, wf_file: Path, content: str) -> bool:
        """Return True for probe/deploy workflows that should skip app CI expectations."""
        return cls._is_probe_workflow(wf_file, content) or cls._is_deploy_workflow(
            wf_file, content
        )

    @classmethod
    def _is_probe_workflow(cls, wf_file: Path, content: str) -> bool:
        """Return True for probe/uptime workflows that should skip app CI expectations."""
        normalized = f"{wf_file.name}\n{content}".lower()
        title = cls._workflow_title(wf_file, content)
        has_probe_name = any(token in title for token in cls._PROBE_NAME_PATTERNS)
        has_probe_command = any(
            token in normalized for token in cls._PROBE_COMMAND_PATTERNS
        )
        has_ci_activity = any(
            token in normalized for token in cls._CI_ACTIVITY_PATTERNS
        )
        return has_probe_name and has_probe_command and not has_ci_activity

    @classmethod
    def _is_deploy_workflow(cls, wf_file: Path, content: str) -> bool:
        """Return True for deploy-only workflows that are not expected to run app tests."""
        normalized = f"{wf_file.name}\n{content}".lower()
        has_deploy_name = any(
            token in normalized for token in cls._DEPLOY_NAME_PATTERNS
        )
        has_deploy_command = any(
            token in normalized for token in cls._DEPLOY_COMMAND_PATTERNS
        )
        return has_deploy_name and has_deploy_command

    @staticmethod
    def _workflow_title(wf_file: Path, content: str) -> str:
        """Return a narrow name/title string for workflow intent checks."""
        match = re.search(r"^\s*name:\s*(.+)$", content, re.MULTILINE)
        declared = match.group(1).strip().strip("'\"").lower() if match else ""
        stem = wf_file.stem.lower().replace("_", "-")
        return f"{stem}\n{declared}"

    # ── Deployment Analysis ────────────────────────────────────────────

    def _scan_deployment(self) -> list[DebtFinding]:
        """Check for deployment automation."""
        findings: list[DebtFinding] = []
        root = self.config.project_root

        deployment_indicators = {
            "dockerfile": list(root.glob("**/Dockerfile*"))
            + list(root.glob("**/Containerfile*")),
            "docker_compose": list(root.glob("**/docker-compose*.yml")),
            "kubernetes": list(root.glob("**/*.yaml")),
            "terraform": list(root.glob("**/*.tf")),
            "ansible": list(root.glob("**/playbook*.yml")),
            "makefile": root / "Makefile",
            "deploy_script": root / "deploy.sh",
            "heroku": root / "Procfile",
            "fly": root / "fly.toml",
            "vercel": root / "vercel.json",
            "netlify": root / "netlify.toml",
        }

        found_deploy = []
        for name, paths in deployment_indicators.items():
            if isinstance(paths, list):
                if paths:
                    found_deploy.append(name)
            elif paths.exists():
                found_deploy.append(name)

        # Check if there's a Dockerfile but no compose/k8s
        if "dockerfile" in found_deploy and not any(
            d in found_deploy for d in ["docker_compose", "kubernetes"]
        ):
            findings.append(
                self._make_finding(
                    category=DebtCategory.INFRASTRUCTURE,
                    subcategory=DebtSubcategory.DEPLOYMENT,
                    severity=Severity.LOW,
                    title="Dockerfile exists but no orchestration config",
                    description=(
                        "A Dockerfile is present but there's no docker-compose.yml "
                        "or Kubernetes configuration. This makes local development "
                        "and deployment less reproducible."
                    ),
                    metrics={"found": found_deploy},
                    remediation=(
                        "Add docker-compose.yml for local development and multi-service "
                        "orchestration. Consider Kubernetes manifests for production."
                    ),
                    effort_hours=3.0,
                    rule="docker-no-orch",
                )
            )

        if not found_deploy:
            findings.append(
                self._make_finding(
                    category=DebtCategory.INFRASTRUCTURE,
                    subcategory=DebtSubcategory.DEPLOYMENT,
                    severity=Severity.HIGH,
                    title="No deployment configuration detected",
                    description=(
                        "No Dockerfile, deployment scripts, infrastructure-as-code, "
                        "or platform config found. Deployment is likely manual."
                    ),
                    metrics={"deploy_indicators_found": 0},
                    remediation=(
                        "Create at minimum: a Dockerfile for containerization, and "
                        "a deployment script or CI workflow for automated deploys."
                    ),
                    effort_hours=6.0,
                    rule="no-deploy",
                )
            )

        return findings

    # ── Monitoring ─────────────────────────────────────────────────────

    def _scan_monitoring(self) -> list[DebtFinding]:
        """Check for monitoring and observability configuration."""
        findings: list[DebtFinding] = []
        root = self.config.project_root

        monitoring_indicators = {
            "sentry": list(root.glob("**/sentry*")),
            "datadog": list(root.glob("**/datadog*")),
            "prometheus": list(root.glob("**/prometheus*")),
            "grafana": list(root.glob("**/grafana*")),
            "new_relic": list(root.glob("**/newrelic*")),
            "open_telemetry": list(root.glob("**/opentelemetry*")),
            "log_config": list(root.glob("**/log*config*")),
            "health_check": list(root.glob("**/health*")),
            "alert_config": list(root.glob("**/alert*")),
        }

        found_monitoring = []
        for name, paths in monitoring_indicators.items():
            if paths:
                found_monitoring.append(name)

        if not found_monitoring:
            findings.append(
                self._make_finding(
                    category=DebtCategory.INFRASTRUCTURE,
                    subcategory=DebtSubcategory.MONITORING,
                    severity=Severity.MEDIUM,
                    title="No monitoring or observability configuration detected",
                    description=(
                        "No error tracking (Sentry), monitoring (Prometheus/Datadog), "
                        "or health check endpoints found. Without monitoring, production "
                        "issues may go undetected."
                    ),
                    metrics={"monitoring_systems": 0},
                    remediation=(
                        "Add at minimum: application error tracking (Sentry), "
                        "a /health endpoint, and structured logging."
                    ),
                    effort_hours=4.0,
                    rule="no-monitoring",
                )
            )

        # Check for .env file committed (security concern)
        env_file = root / ".env"
        if env_file.exists():
            # Check if it's in .gitignore
            gitignore = root / ".gitignore"
            if gitignore.exists():
                gitignore_content = gitignore.read_text()
                if ".env" not in gitignore_content:
                    findings.append(
                        self._make_finding(
                            category=DebtCategory.INFRASTRUCTURE,
                            subcategory=DebtSubcategory.DEPLOYMENT,
                            severity=Severity.CRITICAL,
                            title=".env file may be committed to git",
                            description=(
                                ".env file exists but is not listed in .gitignore. "
                                "This risks committing secrets to version control."
                            ),
                            file_path=str(env_file),
                            metrics={},
                            remediation=(
                                "Add .env to .gitignore immediately. Use .env.example "
                                "for documented configuration templates. Rotate any "
                                "secrets that may have been exposed."
                            ),
                            effort_hours=0.5,
                            rule="env-committed",
                        )
                    )

        return findings

    # ── Security Configuration ─────────────────────────────────────────

    def _scan_security_config(self) -> list[DebtFinding]:
        """Check for security-related configuration."""
        findings: list[DebtFinding] = []
        root = self.config.project_root

        # Check for dependabot or renovate
        has_dependabot = (root / ".github" / "dependabot.yml").exists()
        has_renovate = (root / "renovate.json").exists() or (
            root / ".renovaterc"
        ).exists()

        if not has_dependabot and not has_renovate:
            findings.append(
                self._make_finding(
                    category=DebtCategory.INFRASTRUCTURE,
                    subcategory=DebtSubcategory.CI_CD,
                    severity=Severity.LOW,
                    title="No automated dependency updates configured",
                    description=(
                        "Neither Dependabot nor Renovate is configured. Automated "
                        "dependency updates help prevent security vulnerabilities "
                        "from lingering."
                    ),
                    metrics={},
                    remediation=(
                        "Enable Dependabot for automated dependency updates and "
                        "security alerts."
                    ),
                    effort_hours=0.5,
                    rule="no-dep-updates",
                )
            )

        # Check for .gitignore presence and quality
        gitignore = root / ".gitignore"
        if not gitignore.exists():
            findings.append(
                self._make_finding(
                    category=DebtCategory.INFRASTRUCTURE,
                    subcategory=DebtSubcategory.CI_CD,
                    severity=Severity.HIGH,
                    title="Missing .gitignore file",
                    description=(
                        "No .gitignore file found. This risks committing build artifacts, "
                        "secrets, and IDE files to version control."
                    ),
                    metrics={},
                    remediation=(
                        "Create a .gitignore file appropriate for the project's tech stack. "
                        "Include patterns for: build outputs, dependencies, IDE files, "
                        "environment files, and OS files."
                    ),
                    effort_hours=0.5,
                    rule="missing-gitignore",
                )
            )

        return findings
