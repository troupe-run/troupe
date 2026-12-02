# Tasks

## 1. Delivered Python is excluded, the 3.12 carve-out goes (Part 1)

- [x] 1.1 Tests first in `scripts/tests/workspace/unit/test_python_versions.py`: a delivered `.py` file missing from
      `extend-exclude` is named; a non-delivered `.py` file in it is named; any `per-file-target-version` entry is
      named; remove the old-target tests. Run them and see the new ones fail.
- [x] 1.2 `pyproject.toml`: add the delivered `.py` files to `[tool.ruff] extend-exclude`, set `force-exclude = true`,
      and remove `[tool.ruff.per-file-target-version]`.
- [x] 1.3 `scripts/python_versions.py`: remove `OLD_TARGET`, `_RUNNER_PYTHON`, `old_target_files()`,
      `_imported_scripts()` and `_old_target_problems()`; add the exclusion and per-file-target checks (design D2);
      update the module docstring. The tests from 1.1 pass.
- [x] 1.4 `ruff format` and `ruff check --fix` troupe's own scripts that lose the `py312` target (`queue_passed`,
      `check_range`, `check_result`, `release_*`); confirm with `git diff` that only those change.
- [x] 1.5 Show a delivered file in PEP 758 syntax passes: put `except A, B:` in a scratch copy of a delivered file,
      run `ruff check` and `ruff format --check` on the repository and on that path, and see both skip it.

## 2. troupe's script steps run on a supported Python (Part 2)

- [x] 2.1 Tests first: a `--python` pin on a dropped version in a workflow, and in a delivered hook, is named; a
      malformed pin is named; an expression pin (`${{ matrix.python }}`, `"$PYTHON"`) isn't; `python3` in a troupe
      workflow is named with its line; `shell: python3 {0}` in a delivered workflow isn't. Run them and see them fail.
- [x] 2.2 `scripts/python_versions.py`: add the `--python` pin and the `python3` checks (design D2). The tests from
      2.1 pass.
- [x] 2.3 `ci.yml`: setup-uv on the `changes` job's push path and in `check`; `queue_passed`, `check_range` and
      `check_result` run with `uv run --no-config --no-project --python 3.14`.
- [x] 2.4 `release.yml`: setup-uv in `release-tags` and `release-notes`, and both scripts run with
      `uv run --no-config --no-project --python 3.14`.
- [x] 2.5 `release-install-check.yml`: setup-uv in `report`; `release_check_report.py` runs with
      `uv run --no-config --no-project --python 3.14`; the `python3 -c` becomes `jq -r .body`.
- [x] 2.6 Update the workflow tests that quote the old commands (`test_ci_workflow.py`, `test_release_workflow.py`).
- [x] 2.7 Run each changed command locally the way the workflow does (`uv run --no-config --no-project --python 3.14
      scripts/<name>.py` with sample input, and `jq -r .body` against a sample `issue.json` compared with the old
      `python3 -c` output), and run `actionlint` if it's available.

## 3. Verify

- [x] 3.1 Simulate the delivery: in a scratch copy, rewrite the hooks, `.claude/settings.json` and a delivered
      workflow to infrastructure#455's form (`--python 3.14`,
      `shell: uv run --no-config --no-project --python 3.14 python {0}`) and a delivered `.py` to `except A, B:`;
      `python_versions.problems()` reports nothing, and with `--python 3.13` it names the file.
- [x] 3.2 `uv run scripts/check.py` passes.

## Workflow follow-up

- Draft PR `Closes #602`; act on Claude's review; mark ready; archive; the owner merges before infrastructure#455's
  apply.
