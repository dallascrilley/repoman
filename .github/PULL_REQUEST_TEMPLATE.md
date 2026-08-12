## What this changes

<!-- One or two sentences. Link the issue if there is one. -->

## Does it move the numbers?

If this changes default scan scope, collection heuristics, CI exit semantics,
deduplication, or severity and impact defaults, add a CHANGELOG entry with a
before/after bullet. See [CONTRIBUTING.md](../CONTRIBUTING.md).

- [ ] No change to findings or scores for an unchanged repository
- [ ] Numbers move, and CHANGELOG.md says how

## Checks

- [ ] `ruff check .`
- [ ] `black --check .`
- [ ] `pytest`
- [ ] `plumbline --fail-on-low-signal`
