# Rule Packs Design

## Goal

Rule packs let the scanner apply higher-specificity detectors for known stacks without
turning every framework convention into a default global rule. The base scanners remain
language-generic; packs opt projects into narrower framework knowledge when the team
wants better actionability and is willing to accept a tighter contract.

## Configuration Shape

`ScannerConfig` now exposes:

```yaml
rule_packs:
  enabled:
    - typescript
    - react
  advisory_only:
    - github-actions
  fail_on_unknown: false
```

Semantics:

- `enabled`: Pack ids that may contribute additional detectors, heuristics, or recommendations.
- `advisory_only`: Pack ids that should emit findings as non-gating/advisory until trust is proven.
- `fail_on_unknown`: If `true`, config loading should eventually reject unknown pack ids; for now it reserves the contract.

Boundary with `language_overrides`:

- `language_overrides` is for tool selection and low-level parser behavior.
- `rule_packs` is for framework-aware detector bundles and recommendation logic.
- A pack may depend on a language override, but it should not replace the language layer.

## Pack Contract

Each pack should define:

1. Detection scope
   - Exact file types, directories, or config markers that activate the pack.
   - Example: `react` should require both TS/JS and React markers (`package.json`, JSX/TSX usage, or framework config).

2. Detector boundaries
   - What the pack is allowed to claim.
   - Example: `github-actions` may inspect workflow structure and commands, but should not infer deployment quality from generic YAML alone.

3. Confidence policy
   - High-confidence pack rules may be scoring/gating.
   - Heuristic or convention-based pack rules should start advisory-only.

4. False-positive controls
   - Explicit exclusions, file patterns, and “do not score” contexts.
   - Example: generated routes, support files, probe workflows, and migration trees.

5. Recommendation templates
   - Pack-specific remediation text and verification advice.
   - Example: React findings should mention component tests, render behavior, and hook extraction rather than generic “add tests”.

## Recommended Initial Packs

### 1. `github-actions`

Why first:

- Bounded surface area: `.github/workflows/*.yml`.
- Strong payoff: current infra findings already inspect workflows.
- Easier trust model: command and workflow-shape detection is more objective than app-level architectural conventions.
- Lowest blast radius for false positives because activation is explicit and file-scoped.

Suggested first rules:

- Separate app CI workflows from probe/scheduled health workflows.
- Recognize modern JS/TS test and lint commands.
- Flag workflows that deploy without any preceding validation job.
- Flag workflows with matrix drift or duplicated setup steps as maintainability debt.

False-positive controls:

- Never require app tests/lint in probe-only workflows.
- Do not infer deploy correctness from reusable workflow calls unless the called workflow is available locally.
- Treat unknown custom composite actions as evidence gaps, not automatic failures.

### 2. `typescript`

Suggested scope:

- `tsconfig.json`, `.ts`, `.tsx`, `package.json`.

Good candidate rules:

- Path alias sprawl without matching test/config coverage.
- Excessive `any` / `@ts-ignore` density as advisory-only at first.
- Divergence between source/test naming conventions and TS path structure.

False-positive controls:

- Generated files must already be excluded before pack logic runs.
- Pure declaration files (`.d.ts`) should not count as missing-test sources.

### 3. `react`

Suggested scope:

- TSX/JSX plus React dependency markers.

Good candidate rules:

- Oversized component files with mixed data-fetch + rendering + event logic.
- Missing colocated tests for interactive components.
- Hook-heavy components with excessive branching or state fan-out.

False-positive controls:

- Layout-only JSX depth must not count as control-flow nesting.
- Storybook/demo files should not count as production source debt by default.

### 4. `python`

Suggested scope:

- `pyproject.toml`, `requirements*.txt`, `.py`.

Good candidate rules:

- Framework-aware test matching for Django/FastAPI entry points.
- Missing `coverage.xml` or CI export when `.coverage` exists.
- Overly broad exception swallowing in service/controller layers.

False-positive controls:

- Exclude migrations, generated clients, and fixtures from scoring.
- Treat management/utility scripts separately from importable application modules.

### 5. `django-fastapi`

Suggested scope:

- Activated only when Django or FastAPI markers are present.

Good candidate rules:

- Route/view modules without tests.
- Serializer/schema drift hints.
- App/service layer concentration in `views.py` or endpoint handlers.

False-positive controls:

- Do not treat framework bootstrap files as missing-test sources.
- Keep framework-specific routing assertions advisory until test mapping is proven.

### 6. `terraform`

Suggested scope:

- `.tf`, `.tfvars`, module layout.

Good candidate rules:

- Root-module sprawl.
- Missing validation/plan automation.
- Repeated module patterns indicating extractable shared modules.

False-positive controls:

- Vendor/cache dirs and generated plans must be excluded.
- Lockfile/provider warnings should cite exact files, not project-wide assumptions.

## Detector Boundary Rules

All future rule packs should follow these limits:

- Packs may enrich existing scanners; they should not silently create a new scoring model.
- Packs must attach evidence for every claim that depends on conventions rather than syntax.
- If a rule needs network access or third-party registry lookups, it belongs behind explicit opt-in and should start advisory-only.
- If a pack cannot prove project activation from local files, it should not run.

## First Implementation Recommendation

Ship `github-actions` first.

Reasoning:

- It already has a natural home in `InfrastructureDebtScanner`.
- Recent bug fixes already improved command recognition and workflow classification.
- The file boundary is explicit and easy to test with fixtures.
- It provides visible user value without reopening language-parser complexity.

Implementation order after this design:

1. Add a local registry of known pack ids and activation markers.
2. Gate framework-specific detector branches behind `config.rule_packs.enabled`.
3. Start with advisory-only mode for new rules.
4. Promote only rules with regression fixtures and low false-positive rates into scoring/gating behavior.
