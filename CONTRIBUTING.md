# Contributing to Tech Debt Scanner

## Changelog discipline for default-behavior changes

When you change **default scan scope**, **collection heuristics**, **CI exit semantics**, **deduplication**, or **severity / impact defaults** (anything that alters numbers or findings for the same repo between releases):

1. Add a dated entry to [CHANGELOG.md](CHANGELOG.md) under the next version with a crisp **Before / After** bullet and migration tip (config key, CLI flag, or baseline refresh).
2. If the change touches CI or low-signal gates, cross-link [docs/solutions/ci-semantics-low-signal-vs-ci.md](docs/solutions/ci-semantics-low-signal-vs-ci.md).
3. Prefer **commented** YAML examples in [config.yaml](config.yaml) plus a short note in [AGENTS.md](AGENTS.md) when product rules are not obvious from code.
4. Extend or add a focused pytest that locks the new contract (collection, dedupe, CLI exit order, or NDJSON ordering).
5. For **brownfield adoption**, keep [docs/migration-existing-repos.md](docs/migration-existing-repos.md) accurate when rollout order, gates, or baseline defaults change.

This keeps dogfood consumers and agents from being surprised by silent default shifts.
