# Tasks

## 1. The pinning test, red first

- [x] 1.1 Add `test_no_file_the_size_gate_measures_is_skipped` to `scripts/tests/integration/` (design D2), ported from
  infrastructure's `scripts/tests/test_guard_check_paths.py`; verify it fails on today's `scripts/check-paths.toml`,
  naming a main spec under `openspec/specs/` and the `openspec/**` skip entry, and record the failing output in the PR.
- [x] 1.2 Check that a declaration skipping only an unmeasured path (such as `openspec/changes/archive/**`) passes the
  test's logic, so it isn't simply refusing every skip: pinned by
  `test_skipping_only_the_archive_skips_nothing_the_size_gate_measures`, beside
  `test_skipping_openspec_would_skip_a_main_spec_the_size_gate_measures`.

## 2. The declaration

- [x] 2.1 In `scripts/check-paths.toml`, replace `[skip]` with `[scopes.openspec]` (`paths = ["openspec/**"]`, no
  `tests`), with a comment saying why (design D1, #733); verify the test from 1.1 passes and
  `uv run scripts/guard.py check-scope` on `openspec/specs/runs/spec.md` answers `openspec`.
- [x] 2.2 Update `scripts/tests/unit/test_check_scope.py`: its troupe-declaration test's `with-openspec` case now
  expects `("docs", "openspec")`, and its name says what it checks; add a case that `openspec/` alone answers
  `("openspec",)`; verify with `uv run pytest scripts/tests/unit/test_check_scope.py`.
- [x] 2.3 Verify `uv run scripts/check_paths_reach.py` reports no disagreement and
  `uv run pytest scripts/tests/unit/test_check_paths_reach.py` passes with the new scope.

## 3. What it runs

- [x] 3.1 Show a scope of `openspec` runs every gate and no tests: `uv run scripts/check.py --scope openspec` passes and
  says no test is tagged `openspec`; record its time in the PR.
- [x] 3.2 Show the size gate catches a grown spec: pin it with
  `test_a_main_spec_grown_past_the_limit_fails_the_size_gate`, and, with a main spec grown past 49,152 bytes in the
  working tree (reverted after), run `uv run scripts/check.py --scope openspec`, what the commit guard runs for it;
  verify the size gate fails naming the spec. Record the output in the PR.
- [x] 3.3 Show a test that reads a file under `openspec/` untagged still fails, naming the `openspec` tag (spec
  scenario "A test that reads OpenSpec artifacts"); verify with a throwaway test run against the real declaration,
  recorded in the PR.

## 4. Docs and specs

- [x] 4.1 `README.md`: the commit and CI paragraphs say a change only to `openspec/` runs every gate but no tests, not
  that it skips the check; verify the docs tests pass (`uv run scripts/check.py --scope docs`).
- [x] 4.2 `contributing/quality-gates.md` ("Archiving can push a spec over the limit") and
  `contributing/working-on-a-pr.md` (validate after archiving): the archive commit now runs the size gate; verify
  `grep -rn "skips, size gate" contributing README.md` finds nothing.
- [x] 4.3 `pyproject.toml`'s ruff comment: it no longer says CI skips the check for `openspec/`; verify no other file
  says troupe skips `openspec/**` (`grep -rn "openspec/\*\*" --exclude-dir=archive` outside the change itself).
- [x] 4.4 Raise an issue (#743) to split `openspec/specs/quality-check/spec.md`, which this change leaves 68 bytes
  under the limit (design, Risks), on the roadmap board; verify with `gh issue view <n> --json projectItems`.

## 5. Check

- [x] 5.1 `uv run scripts/check.py` passes (full check, with the coordinator's slot).

## Workflow follow-up

- Draft PR closing #733; act on Claude's review; mark ready; archive (check the size gate passes on the archive
  commit); send ready-to-queue to the coordinator.
