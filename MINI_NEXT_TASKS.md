# Mini Handoff — tech-debt-scanner

## Verified wins

- Local source checkout to mirror on mini: `/Users/dallascrilley/Code/tech-debt-scanner` -> `~/Code/tech-debt-scanner`.
- Local branch is `main` at `3a86beeb77567dc3002fb42a38471b0a770cb47c`, ahead of `origin/main` by 3 commits.
- Review of the saved ARAWC scan isolated four concrete scanner defects now tracked in `td`:
  - `td-dc7ea6` Exclude generated frontend/ORM artifacts from debt scoring
  - `td-dcd40b` Replace indentation-only deep nesting heuristic
  - `td-565d97` Recognize `pnpm`/Vitest/Playwright CI test steps
  - `td-0e887c` Refine test-debt heuristics for setup files and source-test matching
- Highest-value corrected reading from the ARAWC report:
  - raw reported score was `141/1000`
  - excluding generated-file noise raised the modeled score to about `298`
  - excluding generated-file noise plus indentation-only deep-nesting noise raised it to about `636`

## Failed attempts

- Treating the raw ARAWC `141/F` result as trustworthy failed after manual review.
  - `src/generated/prisma/**` was scored as actionable debt even though it is generated output.
  - the deep-nesting rule is indentation-based, so TSX/JSX layout indentation created large false-positive clusters.
  - `.github/workflows/ci.yml` was falsely flagged as lacking tests even though it runs `pnpm test`, coverage, ETL Vitest, and Playwright.
  - `src/test/setup.ts` was falsely flagged as a test file without assertions.
- No sync or SSH failures were hit during prep; the only remote blocker found was that `~/Code/tech-debt-scanner` did not exist yet on mini, so this handoff uses clone/sync rather than fast-forward.

## Remaining queue

1. Start `td-dc7ea6`.
Next action: make generated paths non-scoring or excluded by default, add a regression test that uses generated Prisma-like fixtures, then re-run the targeted tests.

2. Start `td-dcd40b`.
Next action: replace or disable the indentation-only deep-nesting rule for TS/TSX so JSX layout depth is not treated as control-flow complexity.

3. Start `td-565d97`.
Next action: expand CI command detection to cover `pnpm`, `vitest`, `playwright`, and `biome`, with a regression test using the ARAWC-style `ci.yml`.

4. Start `td-0e887c`.
Next action: stop classifying setup/support files as test cases and strengthen source-to-test matching beyond stem equality.

## Cold-start commands

```bash
cd ~/Code/tech-debt-scanner
td usage -q
td start td-dc7ea6
pytest -q tests
ruff check .
```

## Do not

- Do not use the raw `141/F` ARAWC report as a truthy product demo until `td-dc7ea6` and `td-dcd40b` land.
- Do not start with portfolio/control-plane work before the detector-fidelity bugs above are fixed.
- Do not overwrite `.todos/issues.db` manually on mini; use the synced copy from this handoff.
