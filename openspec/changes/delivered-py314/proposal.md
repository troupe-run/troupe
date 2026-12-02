# Proposal

## Why

troupe-run/infrastructure#455 moves infrastructure to Python 3.14 and pins every place its delivered scripts run to
the supported Python (owner decision, 2026-12-02: "pin them, drop 3.12"). Its `ruff format` at `py314` then rewrites
`except (A, B):` as PEP 758's `except A, B:` in delivered files such as `scripts/guard.py` and `mutation_state.py`.
troupe still holds those files to a per-file `py312` ruff target (python-current-minus-one design D4), which can't
parse that syntax, so the first delivery would turn troupe's check red. troupe's own CI and release steps also still
run scripts on the runner's own `python3` (Ubuntu 24.04's 3.12), which is the reason that target existed. This is
[troupe-run/troupe#602](https://github.com/troupe-run/troupe/issues/602), troupe's half of #455; its first part must
be on main before #455's apply.

## What Changes

- **Delivered Python isn't linted or formatted here.** Every `.py` file in `.github/guard-delivery.json` joins
  `[tool.ruff] extend-exclude`, with `force-exclude = true` so a ruff run that names one of them skips it too. They're
  linted and formatted at their source, in troupe-run/infrastructure. The version check fails when a delivered `.py`
  file is missing from the list, or when the list excludes a `scripts/` Python file that isn't delivered.
- **The 3.12 carve-out goes.** `[tool.ruff.per-file-target-version]`, and `OLD_TARGET`, `_RUNNER_PYTHON`,
  `old_target_files()` and its check in `scripts/python_versions.py`, and their tests. Every Python file troupe lints
  targets the lowest supported version, like the rest of troupe. This replaces python-current-minus-one design D4.
- **troupe's own script steps run on a supported Python.** `ci.yml` (`queue_passed.py`, `check_range.py`,
  `check_result.py`), `release.yml` (`release_tags.py`, `release_notes.py`) and `release-install-check.yml`
  (`release_check_report.py`) set up uv and run `uv run --no-config --no-project --python 3.14 scripts/….py`, the
  form infrastructure#455 delivers; `ci.yml`'s `guard.py check-scope` step takes it too. The report job's
  `python3 -c` that prints the issue body becomes `jq -r .body`.
- **The version check covers `--python` pins.** Every literal `--python 3.X` in a workflow or a delivered file (the
  delivered git hooks, `.claude/settings.json` and workflows, once #455 pins them) must name a supported version. An
  expression (`${{ matrix.python }}`, `"$PYTHON"`) isn't a pin. Each October infrastructure moves its pin first, so
  troupe's check accepts either supported version.
- **troupe's own workflows don't run the runner's `python3`.** The check fails naming the workflow and line when a
  workflow troupe owns (one not in the delivery manifest) runs `python3`. Delivered workflows are checked at their
  source.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `python-support`: single-version pins include `--python` pins in workflows and delivered files; troupe's own
  workflows run no script on the runner's `python3`; delivered Python is excluded from troupe's ruff, kept in step
  with the delivery manifest.

## Impact

- **Files:** `pyproject.toml`, `scripts/python_versions.py` and
  `scripts/tests/workspace/unit/test_python_versions.py`, `.github/workflows/ci.yml`, `release.yml` and
  `release-install-check.yml`, and the workflow tests that quote the old commands
  (`scripts/tests/unit/test_ci_workflow.py`, `test_release_workflow.py`).
- **CI:** the `changes`, `check`, `release-tags`, `release-notes` and install-check `report` jobs each gain a
  setup-uv step, and uv fetches Python 3.14 on the runner (a few seconds).
- **troupe-run/infrastructure#455:** can deliver py314-formatted files once this is on main; its pin (3.14, its own
  `requires-python` lower bound) is one of troupe's supported versions.
- **Users:** none; this is repository tooling.
