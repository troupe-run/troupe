# Proposal

## Why

main is red (#615, CI run 46992967036 on c49df4b). troupe-run/infrastructure#456 delivered git hooks and Claude Code
settings that run the guard with `uv run --quiet --no-project --python 3.14 python ...`. Two things in
`scripts/tests/workspace/unit/test_python_versions.py` assumed the old, unpinned form:

- `pin_hook` writes a pin into `.githooks/pre-commit` by replacing `--no-project python`, which the hook no longer
  has, so the three delivered-hook tests fail before they check anything.
- `move_window`, next October's change in "every place", moves troupe's window to 3.15–3.16 and rewrites `--python`
  in every workflow, delivered ones included, but not the delivered hooks and settings, whose 3.14 pins are then
  flagged. Delivered files aren't troupe's to move: infrastructure changes them, and it moves first, to a version
  both windows support.

## What Changes

- `pin_hook` replaces the hook's delivered `--python 3.X` pin, whatever version it is, with the one under test.
- `move_window` moves troupe's own files only: it leaves every file in the delivery manifest alone.
- The window-move test does infrastructure's move first (every delivered pin set to the highest supported version,
  checked clean on troupe's current window), then troupe's, and checks there are no problems.
- `scripts/runner_capacity.py`, delivered to main while this was queued, joins `[tool.ruff] extend-exclude`, as
  the python-support spec requires of every delivered `.py` file.
- `python_versions.py` and the python-support spec are unchanged: a delivered pin must still name one of troupe's
  supported versions.

## Capabilities

None changed: the tests now match the python-support spec's existing delivered-pin requirement.

## Impact

`scripts/tests/workspace/unit/test_python_versions.py`, and one line of `pyproject.toml`.
