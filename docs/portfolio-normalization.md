# Portfolio Scoring Normalization

## Goal

Single-repo debt scores are useful for local trend tracking, but they are not directly
safe for cross-repo comparison. The current score model normalizes only by
`log2(total_lines)`, which helps with size but does not account for language mix,
repository age, confidence maturity, or inherited legacy debt.

This document defines how portfolio comparisons should work without replacing the
existing repo-local `DebtScore.total`.

## Inputs

Portfolio normalization should consume only inputs already available locally or
explicitly derivable from scan artifacts:

- Raw repo score
  - `result.score.total`
- Repo size and density
  - `total_lines_scanned`
  - `total_files_scanned`
  - findings per KLOC
- Severity distribution
  - critical / high / medium / low counts
- Category mix
  - per-category deductions or category scores
- Confidence maturity
  - advisory finding count
  - advisory ratio vs scored findings
- History maturity
  - number of historical scans
  - trend stability / volatility
- Churn context
  - commits per month, files touched per month when available
- Repo age / inherited debt proxy
  - first scan age or baseline age, not git birthday assumptions alone
- Stack markers
  - language mix and enabled rule packs, to explain comparability limits

## What Not To Normalize Away

- Repeated critical findings should still dominate.
- A repo should not look healthy just because it is very large.
- Advisory-only findings should influence confidence bands, not the core score.
- Unknown stack coverage should reduce trust in comparisons, not silently distort them.

## Formula Candidates

### 1. Size-Only Baseline

Formula:

- Keep current score as-is.
- Portfolio rank = raw score percentile across repos.

Pros:

- Very simple.
- No new model risk.

Cons:

- Overweights language/tooling differences.
- Penalizes older repos with inherited debt but no current regression trend.

Verdict:

- Not sufficient for portfolio use by itself.

### 2. Z-Score Within Cohorts

Formula:

- Group repos by coarse cohort: primary language + repo size band.
- Compare score and finding density as z-scores within cohort.

Pros:

- Better apples-to-apples comparison.
- Explains outliers clearly.

Cons:

- Needs enough repos per cohort.
- Can be noisy for small portfolios.

Verdict:

- Good secondary lens, not enough as the only portfolio score.

### 3. Hybrid Weighted Normalization (`hybrid_v1`)

Recommended.

Compute a portfolio score from four components:

1. Raw health
   - Base from `result.score.total`
2. Density pressure
   - Penalize excessive critical/high findings per KLOC
3. Confidence maturity
   - Discount score trust when advisory ratio is high or rule-pack coverage is sparse
4. Trend behavior
   - Reward stable improvement, penalize sustained worsening

Suggested output:

- `portfolio_score`: 0–100
- `portfolio_band`: strong / watch / risk / severe
- `confidence_band`: high / medium / low
- `cohort_rank`: percentile within language-size cohort

Illustrative formula:

```text
base = repo_score / 10

critical_density_penalty = min(25, critical_per_kloc * 8)
high_density_penalty = min(15, high_per_kloc * 3)
trend_adjustment = clamp(avg_delta_per_scan / 5, -10, +10)
confidence_penalty = clamp(advisory_ratio * 20, 0, 15)

portfolio_score =
  clamp(
    base
    - critical_density_penalty
    - high_density_penalty
    - confidence_penalty
    + trend_adjustment,
    0,
    100
  )
```

Why this is preferred:

- Keeps the familiar local score intact.
- Adds density and trend context without hiding critical debt.
- Makes confidence explicit instead of pretending low-trust findings are equally comparable.

## Cohorts

Normalization should not compare every repo against every other repo directly.

Recommended cohort keys:

- Primary language family
  - Python
  - TypeScript/JavaScript
  - JVM
  - Infrastructure-heavy
- Size band
  - XS: <10 KLOC
  - S: 10–50 KLOC
  - M: 50–200 KLOC
  - L: 200 KLOC+
- Optional stack marker
  - `react`
  - `django-fastapi`
  - `terraform`
  - `github-actions`

If a cohort has fewer than `portfolio.min_repos`, the report should fall back to
language-family comparison and mark the result as lower confidence.

## Risks

### 1. False precision

A single numeric portfolio rank can imply certainty the detector does not have.

Mitigation:

- Always emit `confidence_band`.
- Show component breakdown alongside the score.

### 2. Legacy-repo punishment

Older repos with long-lived inherited debt can appear worse than fast-moving but newly messy repos.

Mitigation:

- Include trend and baseline age as explicit context.
- Show both current burden and recent direction.

### 3. Language bias

Different scanners have different fidelity across stacks.

Mitigation:

- Compare within language-size cohorts first.
- Surface active rule packs and advisory ratios in the report.

### 4. Data sparsity

Small portfolios do not support stable cohort statistics.

Mitigation:

- Require a minimum cohort size.
- Fall back to descriptive ranking rather than normalized scoring when sparse.

## Minimum Useful Portfolio Report

The first useful portfolio output does not need dashboards. A JSON/Markdown report is enough.

Per repo, include:

- repo name
- raw score and grade
- portfolio score
- confidence band
- language-size cohort
- percentile within cohort
- critical/high density per KLOC
- advisory ratio
- trend direction
- top two risk categories

Portfolio summary should include:

- total repos scanned
- cohort definitions used
- top 5 highest-risk repos
- top 5 fastest-worsening repos
- category hotspots across the portfolio
- repos excluded or downgraded due to low confidence / sparse cohorts

## Recommendation

Adopt `hybrid_v1` as the first portfolio strategy and keep it advisory-only at launch.

Reasoning:

- It is interpretable.
- It preserves existing repo-local scores.
- It exposes uncertainty instead of hiding it.
- It can be computed from current scan outputs with minimal new infrastructure.

## Next Implementation Steps

1. Add a portfolio report model that wraps existing `ScanResult` outputs.
2. Compute cohort keys from language markers and size bands.
3. Emit advisory-only portfolio scores in JSON/Markdown first.
4. Validate on a small mixed portfolio before freezing coefficients.
