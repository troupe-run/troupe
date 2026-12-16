# Tasks

## 1. The scopes

- [x] 1.1 Add `troupe_unit` and `troupe_integration` to `scripts/check-paths.toml` (design D1), each with a comment
  saying why, and tag the flake campaign's selection test with both. Verify with `guard.check_scope` tests in
  `scripts/tests/` for each kind of commit:
  - a unit test only (`troupe_unit`);
  - unit and integration tests (both);
  - a test with `openspec/` files (adds `openspec`);
  - a test and a store-text source file (`store_text`, `troupe_unit`);
  - a docs-only change (`docs`);
  - a comment-only core source change (full, design D4);
  - a core source file (full);
  - an unscoped path: a core helper with a test, `tests/fixtures/`, a new `packages/troupe/tests/smoke/` directory
    (full).
- [x] 1.2 Update any test that pins core as wholly unscoped (such as
  `scripts/tests/workspace/unit/test_check_paths_scopes.py`). Verify that it passes with the new declaration.

## 2. Narrowing to the changed test modules

- [x] 2.1 Add the changed-file listing and narrowing plan to `scripts/check.py` (design D2): the narrowed scopes in one
  constant; per scope, narrow, or go wide with the reason. Verify with unit tests on temporary git repositories:
  - a staged change to one test module narrows to it;
  - an untracked new test module is included;
  - a clean tree goes wide;
  - a deleted module goes wide;
  - a non-test file in the scope goes wide;
  - git failing goes wide, naming why;
  - a change outside the scope doesn't count.
- [x] 2.2 Add `scripts/narrow_pytest.py` (design D3), loaded with `-p` in `pyproject.toml`'s addopts, with `--narrow`
  and `--narrow-beside`. Verify with pytester tests:
  - without `--narrow`, nothing is deselected;
  - a narrowed scope keeps only its listed files;
  - a test carrying a `--narrow-beside` tag is kept;
  - the result is the same under xdist (`-n 2`).
- [x] 2.3 Pass the plan from `check.py`'s `gates()` to pytest, and print what was narrowed and why. Verify with
  check.py tests on the commands it builds:
  - full check unchanged;
  - `--scope docs` unchanged;
  - `--scope troupe_unit` narrowed;
  - `--scope store_text --scope troupe_unit` keeps `store_text` beside.
- [x] 2.4 Put `narrow_pytest.py` in no scope, beside the other plugins. Update the spec text that lists those plugins,
  and `check_paths_reach.py`'s full-check modules if needed. Verify with `test_check_paths_reach.py` and the declaration
  tests.

## 3. Checks

- [x] 3.1 Run the full check with the slot (`uv run scripts/check.py`), which runs guard_pytest's read check over both
  new scopes. Fix any untagged reads it finds. Verify: all gates pass.
- [x] 3.2 Run the commit guard's path for real: stage a one-line change to a core unit test, and confirm the guard
  announces `--scope troupe_unit` and that check.py names the narrowed file. Verify from the hook output.

## 4. Measurements

- [x] 4.1 With the slot, time each kind of commit through check.py, as the guard would run it:
  - a unit test (`--scope troupe_unit`, narrowed);
  - an integration test (`--scope troupe_integration`, narrowed);
  - each whole scope (what PR CI runs);
  - docs (`--scope docs`);
  - comment-only and source (the full check).

  Record the gate and test times in design.md's Measurements and in the pull request body. Verify: the numbers are in
  both.

## Workflow follow-up

- Draft PR closing #823, review, ready, archive, ready-to-queue to the coordinator (the owner queues: it touches
  `scripts/`).
