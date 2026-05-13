# 10x Analysis: Tech Debt Scanner
Session 2 | Date: 2026-05-13

## Current Value
Tech Debt Scanner has moved past "score my repo" and is now a debt workflow CLI. The current product scans repos across six categories, assigns stable fingerprints, supports baselines and suppressions, emits PR-review comments and NDJSON for precommit, explains individual findings, projects debt trends, and converts findings into remediation work packets and GitHub issue packets.

That means the core user action is no longer just "run a scan." It is:
1. Scan a repo or changed files.
2. Filter to new or review-relevant debt.
3. Understand why the tool thinks this matters.
4. Hand the work to a human, CI gate, or agent.

Likely primary users today are engineering leads, platform/DevEx owners, repo maintainers, and AI-assisted operators who need debt findings that are actionable inside existing workflows, not in a separate dashboard.

Evidence from the repo:
- `README.md` positions the product around CI, baselines, suppressions, PR review, explain, trend tracking, and issue export.
- `tech_debt_scanner/core.py` shows the real pipeline already includes dedupe, suppressions, work-packet generation, forecast analysis, baseline handling, and multiple workflow-oriented reporters.
- `tech_debt_scanner/work_packets.py` proves the product is already aiming at dependency-ordered remediation packets, not just detection.
- `tests/test_pr_review.py`, `tests/test_explain.py`, and `tests/test_github_issue_packets.py` show the trust surface is "actionable inside GitHub and agent loops."
- `tech_debt_scanner/scanners/agent_native_debt.py` creates a differentiated angle: scanning for software that is hostile to AI agents, not just humans.
- `docs/whats-next/2026-05-13_2208.md` shows current launch pressure is trust and automation credibility, especially CI truthfulness and clean install proof.

## The Question
What would make this 10x more valuable from here?

The answer is not "more detectors." The highest-leverage move is turning technical debt from a static report into a closed-loop operating system:

- detect the right debt,
- explain why it matters,
- decide what to do,
- route it to the right owner or agent,
- verify the outcome,
- and learn which debt patterns actually deserve attention.

---

## Massive Opportunities

### 1. Debt Command Center
**What**: Turn the current file-backed workflow into a persistent debt control plane that tracks finding lifecycle, ownership, suppressions, expiry, accepted risk, ROI, verification status, and time-to-remediation across runs and repos.
**Why 10x**: The scanner already has the raw primitives: fingerprints, baselines, suppressions, history, forecasts, work packets, and issue export. What is missing is one operating surface that answers "what matters now, who owns it, and are we getting healthier?" That moves the product from utility to system of record.
**Unlocks**: Team scorecards, debt budgets, SLA-backed suppressions, audit trails, portfolio views, historical trust metrics, executive reporting.
**Effort**: High
**Risk**: Could become bureaucracy if the first version is not opinionated and workflow-native.
**Score**: 🔥

### 2. Safe Fix Execution Loop
**What**: Add a first-class "fix" path for narrow, high-confidence findings: generate candidate patches, show blast radius, run scoped verification, and emit a PR or patch bundle with proof.
**Why 10x**: Detection is useful; resolution changes budgets. The product already knows severity, effort, ROI, fingerprints, work packets, acceptance criteria, and suggested tests. If it can safely close the loop on the easiest 10-20% of findings, it becomes something teams run continuously instead of periodically.
**Unlocks**: Nightly cleanup PRs, "fix top 5 safe items" mode, agent remediation pipelines, provable payback.
**Effort**: Very High
**Risk**: Trust collapses if fixes are noisy or unsafe. This must stay narrow, reversible, and test-gated.
**Score**: 🔥

### 3. Portfolio Benchmarking And Debt Capital Allocation
**What**: Let teams scan many repos into one normalized portfolio model that compares debt by language, repo age, churn, ownership, domain, and business criticality, then recommends where to spend remediation time.
**Why 10x**: Repo-local debt reports help maintainers. Portfolio intelligence helps leaders make staffing and platform decisions. That is where budget authority lives.
**Unlocks**: CTO/VP engineering reviews, agency client audits, M&A diligence, shared platform investment cases, quarterly debt budgets.
**Effort**: Very High
**Risk**: Normalization can become misleading if scores are compared without context.
**Score**: 👍

### 4. Agent-Native Readiness Standard
**What**: Expand the `agent_native_debt` category into a named standard with scorecards, policy packs, and enforcement modes for repos that want to be operable by AI agents.
**Why 10x**: This is the most distinctive angle in the product. Many scanners can say "your function is too long." Very few can say "your repo is hostile to AI execution, recovery, and collaboration."
**Unlocks**: New category leadership, consulting/audit productization, policy templates, repo certification, benchmark datasets.
**Effort**: High
**Risk**: Needs crisp semantics or it will read as vague AI flavoring.
**Score**: 🔥

---

## Medium Opportunities

### 1. Trust Engine For Findings
**What**: Add detector-level confidence calibration, false-positive feedback loops, provenance, and "why this fired" evidence bundles for every high-severity finding.
**Why 10x**: Adoption ceiling is trust, not features. The repo already exposes evidence and confidence fields, plus `--explain`. The next step is systematic trust scoring: which rules are noisy, which findings are consistently suppressed, which rule families correlate with accepted fixes.
**Impact**: Makes CI gates and autofix safe enough to adopt.
**Effort**: Medium
**Score**: 🔥

### 2. Ownership, Routing, And SLA Layers
**What**: Map findings and work packets to teams, directories, codeowners, service tiers, and remediation deadlines.
**Why 10x**: Technical debt gets fixed when ownership is explicit. The scanner already groups by file and dependency order; routing is the missing bridge to actual execution.
**Impact**: Turns scan output into an operational queue instead of a report artifact.
**Effort**: Medium
**Score**: 👍

### 3. Policy Packs By Stack And Intent
**What**: Ship opinionated rule packs for Python services, JS apps, AI agent repos, CLI tools, libraries, and "launch readiness" or "maintenance mode" profiles.
**Why 10x**: Generic technical debt is useful; stack-aware, workflow-aware policy is much more usable. The existing scanners already embed repo assumptions; packaging them intentionally would make the product feel smarter immediately.
**Impact**: Faster setup, better defaults, stronger differentiation.
**Effort**: Medium
**Score**: 👍

### 4. Remediation Economics And Budget Mode
**What**: Add a debt-budget mode that converts current findings and trend into suggested weekly remediation hours, target score dates, and "if you do nothing" projections.
**Why 10x**: Engineering leaders do not allocate points; they allocate people and hours. Forecasting exists already, but the product should answer resourcing questions directly.
**Impact**: Makes debt actionable at planning time, not just code review time.
**Effort**: Medium
**Score**: 👍

### 5. IDE And Review-Surface Presence
**What**: Bring the highest-confidence findings and work-packet hints into the places users already work: PR comments, precommit hooks, editor diagnostics, and agent task prompts.
**Why 10x**: The product already reaches precommit and PR review. Doubling down here gives it daily usage without requiring a separate dashboard habit.
**Impact**: Higher frequency, lower friction, stronger habit formation.
**Effort**: Medium
**Score**: 👍

---

## Small Gems

### 1. `--why-now`
**What**: One command that prints the top 3 debt items most worth fixing now, with plain-English reasoning.
**Why powerful**: Reduces first-run overwhelm and makes the tool feel opinionated.
**Effort**: Low
**Score**: 🔥

### 2. Suppression Expiry Radar
**What**: Show expiring or stale suppressions before users ask.
**Why powerful**: Converts suppressions from hiding places into accountable decisions.
**Effort**: Low
**Score**: 🔥

### 3. Rule Trust Labels
**What**: Tag findings as "high-confidence detector", "heuristic", or "advisory."
**Why powerful**: Users instantly know which rows deserve action versus review.
**Effort**: Low
**Score**: 🔥

### 4. Work Packet Diff View
**What**: Show how a work packet changed between scans: resolved, split, merged, worsened.
**Why powerful**: Makes the remediation workflow feel alive rather than regenerated from scratch.
**Effort**: Low
**Score**: 👍

### 5. `--owner-map`
**What**: Read CODEOWNERS or simple path rules and attach owners to findings.
**Why powerful**: Makes issue export and routing immediately more useful.
**Effort**: Low
**Score**: 👍

### 6. "Can An Agent Fix This?" Flag
**What**: Classify findings by fixability: human-only, agent-assisted, or safe-autofix candidate.
**Why powerful**: Aligns perfectly with the repo's agent-native direction and work-packet architecture.
**Effort**: Low
**Score**: 🔥

### 7. CI Truth Badge
**What**: Emit a tiny machine-readable "launch trust" summary covering scanner version, last green validation, and whether gates are trustworthy.
**Why powerful**: The current launch notes show trust can be undermined by stale proof. This surfaces credibility directly.
**Effort**: Low
**Score**: 👍

### 8. ROI-Sorted Issue Export
**What**: Export only the highest-payback work packets first.
**Why powerful**: Helps teams start with leverage instead of volume.
**Effort**: Low
**Score**: 👍

---

## Recommended Priority

### Do Now
1. **Trust engine for findings** — Why: trust is the gating function for every later workflow; Impact: makes CI, explain, and action surfaces credible.
2. **Ownership and routing layer** — Why: the repo already produces findings and work packets, but not accountable queues; Impact: closes the gap between scan and action.
3. **`Can an agent fix this?` classification** — Why: it fits the current product shape and sharpens the agent-native story immediately; Impact: makes issue packets and work packets more actionable.
4. **Suppression expiry radar** — Why: tiny scope, high credibility payoff; Impact: turns accepted debt into managed debt.

### Do Next
1. **Policy packs by stack and intent** — Why: stronger defaults make the tool feel specialized instead of generic; Unlocks: higher activation and clearer GTM.
2. **Remediation economics / budget mode** — Why: leadership buys hours and risk reduction, not just findings; Unlocks: planning conversations and resourcing decisions.
3. **IDE and review-surface presence** — Why: more frequent usage beats richer standalone reports; Unlocks: habit and prevention loops.

### Explore
1. **Debt command center** — Why: best long-term product direction; Risk: can become process-heavy; Upside: turns the product into the operating system for debt.
2. **Safe fix execution loop** — Why: most transformative if done well; Risk: one bad fix erodes trust; Upside: shifts product from analysis to resolution.
3. **Portfolio benchmarking and capital allocation** — Why: strongest buyer-level leverage; Risk: misleading normalization; Upside: leadership-grade product category.
4. **Agent-native readiness standard** — Why: biggest differentiation opportunity; Risk: category needs crisp framing; Upside: defensible narrative and moat.

### Backlog
1. **More detector breadth** — Why later: the current gap is not a lack of findings; it is trust, routing, and workflow closure.
2. **Hosted dashboard-first UI** — Why later: the CLI and file-backed workflows should prove daily demand before a heavier product surface.
3. **Broad autofix ambition** — Why later: safe, narrow fix classes should come before generalized code transformation.

## Questions

### Answered
- **Q**: What problem does the product solve today? **A**: It helps maintainers and leads find, explain, prioritize, and operationalize technical debt in repos and CI workflows.
- **Q**: What is the strongest existing moat signal? **A**: The combination of work packets, issue export, explainability, and the `agent_native_debt` category.
- **Q**: What is the current adoption constraint? **A**: Trust and workflow closure, not detector count. The repo already has many surfaces; users need confidence that findings are right and actionable.
- **Q**: Where do users likely spend time today? **A**: In CLI output, CI, PR review, explain mode, and downstream issue/task flows rather than in long-form markdown reports alone.

### Blockers
- **Q**: Is the first commercial wedge repo maintainers, DevEx/platform teams, agency audit work, or AI-agent-readiness audits? This changes packaging and GTM language.
- **Q**: Should the next major surface stay file/CLI-native, or is a lightweight local/hosted dashboard now in scope?
- **Q**: How aggressive should the product be about agent execution versus recommendation-only workflows in the next phase?

## Next Steps
- [ ] Define a detector trust model: inputs, labels, and report surfaces.
- [ ] Design owner-routing inputs (`CODEOWNERS`, path rules, manual map).
- [ ] Add a fixability taxonomy for findings and work packets.
- [ ] Specify the first policy packs and their intended buyer/user.
- [ ] Write the product narrative for `agent_native_debt` as a named standard rather than an internal scanner category.
