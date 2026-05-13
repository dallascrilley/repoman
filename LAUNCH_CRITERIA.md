---
project: tech-debt-scanner
owner: Tech Debt Scanner Team
last_reviewed: 2026-05-13
---

## P0 — Launch blockers (cannot ship without)

- id: readme
  feature: README.md exists with install, quickstart, and usage examples
  test: README renders on GitHub; pip install -e . works; tech-debt-scan --help is documented
  proof_required: File exists at repo root and includes all sections
  proof_level: A
  status: validated
  validated_on: 2026-05-13
  proof: README.md

- id: ci
  feature: CI pipeline runs tests, lint, and self-scan on every push/PR
  test: GitHub Actions workflow passes on main branch
  proof_required: CI run green on main
  proof_level: B
  status: validated
  validated_on: 2026-05-13
  proof: ".github/workflows/ci.yml (matrix 3.10/3.11/3.12) + https://github.com/DallasCrilleyMarTech/tech-debt-scanner/actions/runs/25829724764 (success, head dd79574)"

- id: clean-install
  feature: Clean clone installs and runs without hidden dependencies
  test: Fresh clone → pip install -e . → tech-debt-scan produces output
  proof_required: Manual verification on clean environment
  proof_level: B
  status: validated
  validated_on: 2026-05-13
  proof: "python3.12 -m venv /tmp/tds-clean-install; /tmp/tds-clean-install/bin/pip install -e \".[dev]\" from repo root; tech-debt-scan --help OK; tech-debt-scan --project-root <repo> --format json --output-dir /tmp/tds-scan-out wrote debt_report_*.json (verified 2026-05-13, main @ 2874460)."

- id: release-tag
  feature: First semantic version tag exists
  test: git tag v1.0.0 exists and points to a commit on main
  proof_required: Tag visible on GitHub
  proof_level: B
  status: validated
  validated_on: 2026-05-13
  proof: "git tag v1.0.0 → 996ae269d7cf4d74a6bdc1e21bf7935b8761578f (ancestor of main @ 2874460)"

## P1 — Launch-week polish (ship without, but ship soon after)

- id: pypi
  feature: Package published to PyPI
  test: pip install tech-debt-scanner works on a clean machine
  proof_required: PyPI page renders README; pip install succeeds
  proof_level: B
  status: blocking
  validated_on: null
  proof: null

- id: precommit-docs
  feature: Pre-commit hook integration is documented
  test: README or docs include a .pre-commit-config.yaml example
  proof_required: Documentation merged
  proof_level: C
  status: validated
  validated_on: 2026-05-13
  proof: README.md (Precommit Mode + example .pre-commit-config.yaml)

- id: baseline-docs
  feature: Baseline workflow is documented
  test: README explains --baseline-create, --baseline, --baseline-update
  proof_required: Documentation merged
  proof_level: C
  status: validated
  validated_on: 2026-05-13
  proof: README.md (Baseline Management section with CLI examples)

## P2 — Fast-follow (post-launch)

- id: release-notes
  feature: CHANGELOG.md or GitHub releases include notes
  test: Release notes exist for v1.0.0
  proof_required: File or release page exists
  proof_level: C
  status: validated
  validated_on: 2026-05-13
  proof: "CHANGELOG.md at repo root; git tag v1.0.0 (GitHub tag page: https://github.com/DallasCrilleyMarTech/tech-debt-scanner/releases/tag/v1.0.0 — no GitHub Release draft yet)"

- id: multi-py-test
  feature: CI tests against Python 3.10, 3.11, 3.12
  test: GitHub Actions matrix passes on all versions
  proof_required: CI run green
  proof_level: B
  status: validated
  validated_on: 2026-05-13
  proof: "https://github.com/DallasCrilleyMarTech/tech-debt-scanner/actions/runs/25829724764 (jobs test 3.10, 3.11, 3.12 all success)"
