# Safe Autofix Candidate Matrix

## Goal

Autofix should start with finding classes that are:

- narrow in scope
- easy to verify automatically
- easy to revert
- unlikely to change runtime behavior silently

This document ranks autofix candidates into three buckets:

- `do-now`: safe enough for an early autofix implementation
- `pass`: potentially useful, but only after stronger verification or stack-specific support exists
- `defer`: too risky or too semantic for early automation

## Evaluation Axes

Each autofix class should be scored on:

1. Safety
   - Probability of changing runtime behavior unexpectedly
2. Reversibility
   - How easy it is to revert the patch cleanly
3. Testability
   - Whether verification can be automated locally
4. Evidence quality
   - How strong the scanner proof is that the finding is real
5. Expected value
   - Whether the fix removes real debt rather than cosmetic noise

## Verification Tiers

### Tier 0

- Re-run the scanner
- Confirm the targeted finding disappears

### Tier 1

- Tier 0
- Run formatter/linter
- Confirm no syntax or formatting regressions

### Tier 2

- Tier 1
- Run targeted tests for changed files/modules

### Tier 3

- Tier 2
- Run broader project tests or required CI workflow
- Require human review of behavioral assumptions

## Do-Now Candidates

These are the first autofix classes worth implementing. In this document,
`do-now` is intentionally limited to **scanner-side** autofixes, not edits to
the scanned repository itself.

| Autofix class | Why it is safe enough | Required verification | Notes |
|---|---|---|---|
| Normalize future generated-artifact exclusions in scanner config/templates | Scanner-only behavior, easy to verify by rerun | Tier 0 | Restrict to explicit generated paths, never broad filename heuristics |
| Add future detector pattern fixes for newly observed command/workflow variants | Detector-only fix, not repo runtime code | Tier 0 | Best for parser/reporter gaps found by regression fixtures |
| Add deterministic additive report/export content for scanner-owned artifacts | Deterministic text generation, no app runtime risk | Tier 0 | Only for scanner-owned outputs, not target-repo source files |

## Pass Candidates

Useful, but not safe enough for the first wave.

| Autofix class | Why not do first | Required verification if attempted later | Gate to promote |
|---|---|---|---|
| Add or extend `.gitignore` entries for known build/cache artifacts | Safe-ish, but it edits the target repo and can encode stack assumptions | Tier 1 | Restrict to explicit stack-aware templates and human-visible diff review |
| Export `coverage.xml` guidance artifact or CI snippet when `.coverage` exists | Additive, but still mutates target CI/docs and may choose the wrong workflow shape | Tier 1 | Needs pack-aware templates and clear opt-in |
| Insert suppression expiry/owner placeholders for explicitly requested suppressions | Low-risk metadata edit, but it changes accepted-debt state in the target repo | Tier 1 | Require explicit user/workflow confirmation, non-empty owner/reason, mandatory expiry, and no automatic suppression of high/critical findings |
| Add missing test file stubs for clearly untested modules | Can create noise or false confidence | Tier 2 | Need stack-aware templates and explicit TODO assertions |
| Split oversized work packets or issue packets into smaller units | Mostly structural, but can lose important context | Tier 1 | Need deterministic grouping rules with evidence preservation |
| Add README / CONTRIBUTING skeleton sections | Additive, but content quality may be low | Tier 1 | Good once docs templates exist per stack |
| Add missing CI lint/test step stubs to workflows | Helpful, but easy to choose wrong package manager or command | Tier 2 | Needs pack-aware workflow templates (`github-actions`, `python`, `typescript`) |
| Replace obvious legacy dependency version patterns | May break installs or lockfiles | Tier 2 | Needs package-manager-specific verification and likely human confirmation |
| Extract function blocks from `suggested_changes` ranges | Suggestions are useful, but code motion is semantic | Tier 3 | Needs AST-aware rewrite plus tests |

## Defer Candidates

These should not be early autofixes.

| Autofix class | Why defer | Minimum future requirement |
|---|---|---|
| Reduce cyclomatic complexity by rewriting functions | High semantic risk, large blast radius | AST-aware transforms, strong tests, human approval |
| Remove duplicate code by extraction | Requires API design judgment and behavior preservation | Multi-file refactor engine plus targeted verification |
| Rewrite architecture boundaries / dependency structure | Cross-cutting and context-heavy | Design review and staged migration plan |
| Rewrite tests to add assertions automatically | High chance of bogus assertions and false trust | Framework-aware assertion synthesis with runtime evidence |
| Security-sensitive config rewrites | Can silently weaken or break environments | Dedicated security review path |
| Broad dependency upgrades or lockfile churn | Ecosystem-specific failure modes | Dependency-specific verification, changelog inspection, CI proof |

## Recommended First Implementation

Start with **scanner-side autofixes**, not target-repo behavioral rewrites.

Reasoning:

- The scanner already produces deterministic findings, evidence, and work packets.
- Scanner-side fixes have the lowest blast radius.
- The product can prove value by automatically fixing its own detector/config/report quality before it starts editing user application code.

Recommended first autofix set:

1. Generated-artifact exclusion/config normalization for newly discovered false positives
2. Detector pattern updates for newly observed command/workflow variants
3. Additive report/export content fixes for scanner-owned artifacts

Recommended second-wave target-repo candidates:

1. `.gitignore` cleanup suggestions
2. Coverage export / CI snippet additions
3. Explicitly requested suppression metadata scaffolding

## Rules For Early Autofix Admission

A candidate should not enter `do-now` unless it satisfies all of:

- Evidence is explicit and local
- Patch scope is file-local or config-local
- The fix is additive or narrowly subtractive
- Verification can be automated at Tier 0 or Tier 1
- Reverting the patch is trivial

If any of these fail, keep it in `pass` or `defer`.

## Minimum Useful Autofix Report

When autofix ranking is eventually surfaced in product output, each candidate should show:

- autofix class
- bucket: `do-now`, `pass`, or `defer`
- rationale
- required verification tier
- blockers preventing promotion

That gives users a safe starting point without pretending the tool can already perform high-risk refactors autonomously.
