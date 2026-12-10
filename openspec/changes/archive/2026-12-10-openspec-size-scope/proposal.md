# Proposal

## Why

`scripts/check-paths.toml` skips `openspec/**`, saying no gate reads it. The size gate does: `quality-gates.toml`
excludes only `openspec/changes/archive/**` (with fixtures, `uv.lock` and the changelogs), so it measures the main
specs, `openspec/config.yaml` and the active changes. An archive commit stages only `openspec/**`, so it can push a main
spec past its limit with no local warning, and only CI's full check catches it, after the pull request is ready (#733).
infrastructure had the same gap and fixed it in troupe-run/infrastructure#548 (change
`openspec-scope-and-test-deadlines`); this change makes troupe's declaration match.

## What Changes

- `openspec/**` moves out of `[skip]` into a scope, `openspec`, that no test is tagged with. A commit staging only
  OpenSpec files then runs `scripts/check.py --scope openspec`: every gate, the size gate included, and no tests. A pull
  request changing only `openspec/` runs the same on every CI leg, where today it runs no leg.
- `[skip]` is left empty, so the table goes. No other path is skipped today, so nothing else needs moving.
- A test pins it: no tracked file the size gate measures is in `[skip]`. Ported from infrastructure's
  `test_no_file_the_size_gate_measures_is_skipped`, and shown failing on today's declaration before the fix.
- The docs and specs that say troupe skips `openspec/**` say what's true: the README, `contributing/quality-gates.md`,
  `contributing/working-on-a-pr.md`, the ruff comment in `pyproject.toml` and the quality-check spec.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-check`: the declaration scopes `openspec/**` instead of skipping it, and skips no file the size gate
  measures; a test reading `openspec/` untagged fails naming the `openspec` tag; an OpenSpec-only pull request runs the
  scoped check on every leg, after an earlier green push and when a draft is marked ready too; a package commit with
  OpenSpec files runs both scopes; and the requirement that no gate reads OpenSpec artifacts becomes "only the size
  gate".

## Impact

- `scripts/check-paths.toml`, `scripts/tests/unit/test_check_scope.py` (its fixture and the troupe-declaration test),
  a new test in `scripts/tests/integration/` (it runs `git`), `pyproject.toml` (a comment), `README.md`,
  `contributing/quality-gates.md`, `contributing/working-on-a-pr.md`, `openspec/specs/quality-check/spec.md`.
- No delivered file changes: `scripts/guard.py`, `scripts/guard_pytest.py` and `scripts/quality_gates.py` are
  untouched. `scripts/check-paths.toml` is troupe's own.
- Commits and pull requests that change only `openspec/` now run every gate but the tests, where they ran nothing:
  ruff, mypy, the complexity and size gates. That's the cost of catching an oversized spec before CI.
- `openspec/specs/quality-check/spec.md` is 48,364 bytes, 788 under the 49,152 limit, so the delta must keep it there.
- website has the same skip, fixed separately (troupe-run/website#214) the same way.
