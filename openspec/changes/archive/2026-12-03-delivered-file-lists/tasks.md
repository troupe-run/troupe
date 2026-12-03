# Tasks

## 1. Ruff's delivered exclusions from the manifest

- [x] 1.1 `scripts/check.py` reads `.github/guard-delivery.json` and gives each delivered `.py` file to both ruff gates
  as `--extend-exclude` (design D1); a missing manifest means none, an unreadable one stops the check naming the file.
  Verify: unit tests on a copy of the manifest with `scripts/fresh.py` added (the gates exclude it), with no manifest,
  with invalid JSON and with `files` a string (each named).
- [x] 1.2 An integration test runs the two ruff gates' commands in a temporary repository with a badly formatted
  `scripts/fresh.py`: both pass when the manifest lists it, both fail naming it when it doesn't (design D4). Verify:
  the test passes, and fails when 1.1's exclusion is removed.
- [x] 1.3 `pyproject.toml`'s `extend-exclude` keeps `openspec` only, with its comment saying where delivered files are
  excluded; `python_versions._ruff_problems` names any `.py` entry (design D2), and its tests cover a delivered and an
  own entry. Verify: `uv run pytest scripts/tests/workspace/unit/test_python_versions.py` passes.
- [x] 1.4 `contributing/releasing.md`'s note on delivered Python and `python_versions.py`'s docstring say check.py
  takes the exclusions from the manifest. Verify: `grep -n extend-exclude contributing/ scripts/python_versions.py`
  shows no claim that pyproject lists them.

## 2. Python-version tests take delivered examples from the manifest

- [x] 2.1 `test_python_versions.py` picks the delivered Python file, the delivered pinned file and the delivered
  workflow from the manifest, and `pin_hook` replaces every pin, asserting at least one (design D3). Verify: the tests
  pass, and pass again on a copy where `.githooks/pre-commit` gains a second pin.

## 3. `check.py --delivery` (design D5)

- [x] 3.1 `scripts/check.py --delivery` runs ruff lint and format with the manifest's exclusions, `mypy scripts`, and
  pytest on the `scripts` scope, checked against check-paths.toml; refuses `--scope` and `--base`; doesn't turn the
  hooks on; a run selecting no tests fails. Verify: unit tests pin the exact gates and the refusals.
- [x] 3.2 Document `--delivery` in `contributing/quality-gates.md` and check.py's docstring. Verify: the page names
  the command and what it runs.
- [x] 3.3 Run `uv run scripts/check.py --delivery` on this branch with a delivered file overwritten (uncommitted) and
  report its time. Verify: it exits 0; with a broken delivered `guard.py` it exits non-zero naming the tests.

## 4. Whole check

- [x] 4.1 Show a fake manifest entry is named or excluded: run the D4 tests, and record the output in the PR. Verify:
  `uv run scripts/check.py` passes.

## Workflow follow-up

- Draft PR closing #622; act on the review; archive on the branch; owner merges.
