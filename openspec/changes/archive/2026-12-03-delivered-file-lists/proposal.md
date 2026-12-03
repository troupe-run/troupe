# Proposal

## Why

troupe#622. On 2026-12-03 two deliveries from troupe-run/infrastructure turned troupe's main red, each through a
list in troupe that is kept by hand. troupe-run/infrastructure#458 delivered `scripts/runner_capacity.py`, which
`pyproject.toml`'s ruff `extend-exclude` didn't list. troupe-run/infrastructure#456 changed the delivered hooks'
pins, which `test_python_versions.py` had baked in. The check already compares ruff's exclusions with
`.github/guard-delivery.json`, but a comparison can only fail after the delivery lands. The owner decided
(2026-12-03) to fix the class in both repositories. This change is troupe's half: a new or changed delivered file
needs no edit in troupe. troupe-run/infrastructure#460 is the other half, which checks a delivery against each
target before the apply.

## What Changes

- `scripts/check.py` builds ruff's exclusions of delivered Python from the delivery manifest, on every run of
  `ruff check` and `ruff format`. A manifest that can't be read stops the check, naming the file.
- `pyproject.toml`'s `[tool.ruff] extend-exclude` keeps `openspec` and lists no Python file. The check fails when it
  lists one, so the hand-kept list can't come back.
- The Python-version tests take their delivered examples from the manifest: the delivered file with a `--python`
  pin, a delivered Python file and a delivered workflow. They no longer assume how many pins a delivered file has.
- `scripts/check.py --delivery`, the one entry point troupe-run/infrastructure#460 runs on troupe's main with a
  delivery written over it (owner, 2026-12-03): lint and format, mypy on `scripts/`, and the `scripts` scope's tests.
- A survey of every other list of delivered files in troupe, recorded in the design, each one either derived from
  the manifest already or named here.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `python-support`: "Delivered Python is linted at its source" now takes the exclusions from the delivery manifest
  when the check runs, and pyproject's ruff exclusions may list no Python file. A new requirement gives troupe's
  checks for a delivery one entry point.

## Impact

`scripts/check.py`, `scripts/python_versions.py`, `pyproject.toml`, `scripts/tests/workspace/unit/test_python_versions.py`,
a check test for the ruff gates, `contributing/releasing.md`'s note on delivered Python, and the python-support spec.
No delivered file changes. A bare `uv run ruff check .`, run outside `scripts/check.py`, also lints the delivered
files; today all 12 pass troupe's ruff and format.
