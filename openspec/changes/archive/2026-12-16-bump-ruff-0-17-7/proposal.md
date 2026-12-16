# Proposal

## Why

#825: Dependabot's ruff 0.17.6 → 0.17.7 bump (#788) is stuck. Its branch predates #821, which fixed the two F402
errors ruff 0.17.7 reports, so every `check` leg fails on them, and Dependabot ignored both `@dependabot rebase` and
`@dependabot recreate`. Main is clean under ruff 0.17.7 now, so only the bump itself is left, and this change makes it
from current main.

## What Changes

- `pyproject.toml`: the dev dependency's floor goes from `ruff>=0.17.6` to `ruff>=0.17.7`, the same edit #788 makes.
- `uv.lock`: ruff moves from 0.17.6 to 0.17.7 (`uv lock --upgrade-package ruff`). No other package in the lock moves.
- The pull request supersedes #788. Dependabot should close #788 once this merges; if it doesn't, the owner closes it.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: a dev-tool version bump with no behaviour change; `skip_specs: true`)

## Impact

- `pyproject.toml` and `uv.lock`: ruff 0.17.7 for lint and format, locally and in CI.
- No source, test, protocol, schema, error-code, spec or runtime dependency change. design.md is left out: nothing in
  this change needs a technical decision.
