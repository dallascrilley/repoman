# Contributing to Plumbline

Thanks for taking a look. Issues and pull requests are both welcome.

## Setup

```bash
git clone https://github.com/dallascrilley/plumbline.git
cd plumbline
# preferred
uv sync --extra dev
# or: python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
```

## The checks CI runs

Run these before opening a pull request. They are the same four commands
`.github/workflows/ci.yml` runs, on Python 3.10, 3.11, and 3.12.

```bash
ruff check .
black --check .
pytest
plumbline --fail-on-low-signal
```

`plumbline --fail-on-low-signal` is the dogfood step. It scans this repository
and fails only when the scan produced no usable signal. It deliberately does not
assert that Plumbline passes its own `gates:` thresholds, because it does not.

## Where things live

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) is the deep reference: the scan
pipeline, the finding model, fingerprint schema, baseline and suppression file
formats, and the output contracts for each mode. Read it before adding a scanner
or a reporter; both have a short recipe there.

## Changelog discipline for default-behavior changes

When you change **default scan scope**, **collection heuristics**, **CI exit
semantics**, **deduplication**, or **severity / impact defaults** (anything that
alters numbers or findings for the same repo between releases):

1. Add a dated entry to [CHANGELOG.md](CHANGELOG.md) under the next version with a crisp **Before / After** bullet and migration tip (config key, CLI flag, or baseline refresh).
2. If the change touches CI or low-signal gates, cross-link [docs/solutions/ci-semantics-low-signal-vs-ci.md](docs/solutions/ci-semantics-low-signal-vs-ci.md).
3. Prefer **commented** YAML examples in [config.yaml](config.yaml) plus a short note in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) when product rules are not obvious from code.
4. Extend or add a focused pytest that locks the new contract (collection, dedupe, CLI exit order, or NDJSON ordering).
5. For **brownfield adoption**, keep [docs/migration-existing-repos.md](docs/migration-existing-repos.md) accurate when rollout order, gates, or baseline defaults change.

Silent default shifts are the thing to avoid. A scan whose numbers moved for
reasons the changelog does not explain is worse than no scan.

## Scoring changes

The 1000-point model is a designed scale, not a measurement of anything external.
If you change a weight or a threshold, say so in the changelog with the before
and after numbers on this repository, so anyone tracking a trend line can tell a
real improvement from a recalibration.
