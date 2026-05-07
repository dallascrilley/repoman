# 10x Analysis: Tech Debt Scanner
Session 1 | Date: 2026-05-07

## Current Value
Tech Debt Scanner is a Python CLI for turning a repository into a technical-debt report. It already has modular scanners for code, architecture, testing, documentation, and infrastructure debt; an impact analyzer that estimates annual cost, ROI, and remediation roadmap; and console, JSON, and Markdown reporters.

Current users are likely engineering leads, staff engineers, agency operators, and CI owners who need a quick evidence-backed read on debt hotspots. The core action is: run `tech-debt-scan`, inspect findings, then decide what to fix first. The strongest existing value is speed and breadth: the tool scanned itself in roughly 0.15 seconds and produced 105 findings with a category score, severity counts, estimated costs, and a remediation roadmap.

Evidence from the repo:
- `pyproject.toml` exposes `tech-debt-scan` and `tds` CLI commands and positions the package as a static analysis / refactoring tool.
- `tech_debt_scanner/` is already split into scanners, analyzers, reporters, config, models, and utilities.
- `config.yaml` has history and trend settings, but generated reports show `previous_score: null` and an empty `trend_projection`, so the compounding longitudinal value is not yet realized.
- `tech_debt_reports/debt_report_2026-05-07_01-38-04.json` shows the product can already produce a rich self-scan: score 787, grade C, 105 findings, 3 critical, 14 high, 77 medium, 11 low.

## The Question
What would make this 10x more valuable?

The shift is from "scanner that reports debt" to "technical debt operating system": baseline, prioritize, assign, track, prevent regression, and explain tradeoffs in terms leaders can trust.

---

## Massive Opportunities

### 1. Debt Control Plane
**What**: Add a persistent project workspace: baselines, historical runs, accepted risks, suppressions, ownership, SLA, and trend dashboards. The CLI becomes the ingestion surface; the control plane becomes the daily operating surface.
**Why 10x**: One-off reports create awareness. A control plane creates accountability. It turns debt into a managed backlog with trend, ownership, and regression detection.
**Unlocks**: Debt budgets, team-level scorecards, "new debt only" CI gates, audit trails, accepted-risk expiry, executive rollups.
**Effort**: High
**Risk**: Could become heavy process software if the first version is not file-based and CLI-native.
**Score**: 🔥 Must do

### 2. Fix Planner With Agent-Ready Work Orders
**What**: Convert findings into dependency-ordered fix packets: exact files, risk, tests to add/run, expected behavior lock, suggested patch plan, and acceptance criteria. Export as Markdown, JSON, GitHub issues, or agent task bundles.
**Why 10x**: The painful step is not finding debt; it is deciding what to fix safely and handing it to someone or an agent without repeated explanation.
**Unlocks**: Agent execution loops, sprint planning, "fix top 5 ROI items" workflows, team handoffs, before/after validation.
**Effort**: High
**Risk**: Bad recommendations would destroy trust; must cite every recommendation to scanner evidence and local code.
**Score**: 🔥 Must do

### 3. Multi-Repo Portfolio Debt Intelligence
**What**: Scan many repos into one portfolio view: normalize scores, identify systemic patterns, compare teams, expose aging hotspots, and recommend cross-repo platform investments.
**Why 10x**: Leads rarely care about one repo in isolation. They need to know where engineering drag lives across the portfolio and which shared fixes pay back fastest.
**Unlocks**: CTO dashboard, acquisition diligence, agency client audits, quarterly engineering health reviews.
**Effort**: Very High
**Risk**: Needs careful normalization so scores are comparable across repo sizes, languages, and maturity levels.
**Score**: 👍 Strong

### 4. Autofix + Verification Loop
**What**: For selected finding classes, generate patches and run verification: remove dead/commented code, add missing docs stubs, pin dependencies, split long functions, add coverage scaffolds, or open PRs.
**Why 10x**: A scanner that fixes the lowest-risk debt moves from advisory to operational leverage.
**Unlocks**: "Fix quick wins" command, daily cleanup PRs, regression tests before refactors, agent-backed remediation.
**Effort**: Very High
**Risk**: High blast radius if autofixes are not narrow, reversible, and test-gated.
**Score**: 🤔 Maybe, after work orders

---

## Medium Opportunities

### 1. Baseline and New-Debt Gate
**What**: Add a baseline file and CI mode that fails only on new or worsened findings unless configured otherwise.
**Why 10x**: Teams with existing debt cannot adopt strict gates if the first run fails everything. Baseline mode makes adoption possible in messy real repos.
**Impact**: Changes the product from "interesting report" to "safe CI guardrail."
**Effort**: Medium
**Score**: 🔥 Must do

### 2. Suppression Lifecycle
**What**: Support inline and config suppressions with reason, owner, expiry, and last-seen metadata.
**Why 10x**: Without accountable suppression, teams either ignore findings or turn off rules. With expiry, accepted debt becomes visible risk.
**Impact**: Makes the scanner usable in serious repos with intentional exceptions.
**Effort**: Medium
**Score**: 🔥 Must do

### 3. Finding Fingerprints
**What**: Generate stable finding IDs from rule, file, symbol, and context so findings survive line-number churn.
**Why 10x**: Fingerprints power baselines, trends, suppressions, assignments, and "new debt" CI.
**Impact**: Converts reports from snapshots into trackable records.
**Effort**: Medium
**Score**: 🔥 Must do

### 4. GitHub Pull Request Review Mode
**What**: Scan changed files in a PR, compare against baseline, and comment only on new high-impact debt with concise remediation.
**Why 10x**: Developers encounter value at the exact moment debt is introduced.
**Impact**: Prevents new debt without forcing teams to read long reports.
**Effort**: Medium
**Score**: 👍 Strong

### 5. Rule Confidence and Evidence Bundles
**What**: Every finding gets confidence, detector evidence, and "why this matters" proof. Low-confidence rules can be advisory instead of gate-blocking.
**Why 10x**: Static analysis tools lose users when findings feel arbitrary. Confidence preserves trust.
**Impact**: Better adoption, fewer false-positive disputes.
**Effort**: Medium
**Score**: 👍 Strong

### 6. Debt Budget Forecast
**What**: Use history and churn to forecast when a repo crosses risk thresholds and what remediation capacity is needed to reverse trend.
**Why 10x**: The tool already has cost and trend concepts. Forecasting makes it a planning instrument, not only a diagnostic.
**Impact**: Converts "we have debt" into "reserve X hours for Y weeks or risk crosses Z."
**Effort**: Medium
**Score**: 👍 Strong

### 7. Language/Framework Rule Packs
**What**: Add opt-in rule packs for Python, TypeScript, React, Django/FastAPI, Rails, Terraform, and GitHub Actions.
**Why 10x**: Generic debt findings are useful; framework-specific findings are actionable.
**Impact**: Stronger recommendations and market-specific adoption.
**Effort**: Medium
**Score**: 👍 Strong

---

## Small Gems

### 1. `--baseline create`
**What**: One command writes the current state as accepted existing debt.
**Why powerful**: Removes the biggest adoption blocker in legacy repos.
**Effort**: Low
**Score**: 🔥 Must do

### 2. `--new-only`
**What**: Report only findings not present in baseline.
**Why powerful**: Makes CI output short enough that developers will read it.
**Effort**: Low
**Score**: 🔥 Must do

### 3. Stable Finding IDs in Reports
**What**: Add a fingerprint field to JSON/Markdown/console output.
**Why powerful**: Enables linking, suppression, assignment, trend, and dedupe.
**Effort**: Low
**Score**: 🔥 Must do

### 4. `--top-risk N`
**What**: Show only the highest-risk findings by annual cost, severity, and confidence.
**Why powerful**: Gives leaders a useful answer in seconds.
**Effort**: Low
**Score**: 👍 Strong

### 5. `--explain <finding-id>`
**What**: Print detector evidence, remediation, risk, and suggested verification for one finding.
**Why powerful**: Turns a report row into an actionable work item.
**Effort**: Low
**Score**: 👍 Strong

### 6. Report Diff
**What**: Compare two JSON reports and show improved, worsened, new, and resolved debt.
**Why powerful**: Shows progress and validates cleanup work.
**Effort**: Low
**Score**: 🔥 Must do

### 7. GitHub Issue Export
**What**: Export selected findings as issue-ready Markdown with labels and checklist acceptance criteria.
**Why powerful**: Drops findings directly into existing team workflow.
**Effort**: Low
**Score**: 👍 Strong

### 8. Quick Win Definition Fix
**What**: Make quick wins explicit and tunable: low effort, high cost, high confidence, low blast radius.
**Why powerful**: Current generated report can have zero quick wins even with many findings, which weakens the roadmap.
**Effort**: Low
**Score**: 👍 Strong

---

## Recommended Priority

### Do Now
1. Finding fingerprints — Why: unlocks every compounding feature; Impact: reports become trackable records instead of snapshots.
2. Baseline create + new-only mode — Why: makes CI adoption realistic for existing repos; Impact: teams can prevent regression without fixing all old debt first.
3. Report diff — Why: validates progress; Impact: users can show before/after value after cleanup.
4. Quick win scoring tune-up — Why: current output can bury actionability; Impact: first-run report points to safe wins.

### Do Next
1. Suppression lifecycle — Why: serious repos need accountable exceptions; Unlocks: CI gates without rule disabling.
2. PR review mode — Why: value appears where developers already work; Unlocks: new debt prevention.
3. Agent-ready work orders — Why: scanner output becomes executable; Unlocks: delegated remediation and cleanup loops.
4. Rule confidence + evidence bundles — Why: trust is the adoption boundary; Unlocks: stricter gates for high-confidence findings.

### Explore
1. Debt Control Plane — Why: transforms the product from report generator to engineering health operating system; Risk: can overbuild UI/process before file-backed workflow proves value; Upside: recurring daily/weekly usage.
2. Multi-repo portfolio intelligence — Why: strongest buyer value for leads and agencies; Risk: normalization complexity; Upside: CTO-grade dashboard and client audit product.
3. Autofix + verification — Why: ultimate leverage; Risk: unsafe patches or noisy PRs; Upside: product fixes debt, not just detects it.

### Backlog
1. Framework rule packs — Why later: useful after baseline/fingerprint/report-diff foundation exists.
2. Forecasting — Why later: needs reliable historical data first.
3. Hosted dashboard — Why later: CLI/file workflow should prove adoption before service surface.

## Questions

### Answered
- **Q**: What does the product do today? **A**: Fast multi-category repo debt scanning with console, JSON, and Markdown reports.
- **Q**: Where is the biggest leverage? **A**: Persistence and actionability: fingerprints, baselines, diffs, suppressions, and work orders.
- **Q**: What current evidence shaped priorities? **A**: Existing history/trend config, generated report fields, self-scan metrics, and the modular scanner/reporter architecture.

### Blockers
- **Q**: Who is the first target buyer: solo maintainer, engineering lead, agency auditor, or CI/platform team? This changes packaging, default reports, and integrations.

## Next Steps
- [ ] Design finding fingerprint schema.
- [ ] Add baseline file format spec.
- [ ] Add report diff command spec.
- [ ] Define quick-win scoring formula.
- [ ] Decide first workflow: CI prevention, cleanup planning, or portfolio audit.
