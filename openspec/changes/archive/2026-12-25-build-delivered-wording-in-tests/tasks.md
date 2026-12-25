# Tasks

## 1. Build the wording from the delivered scripts

- [x] 1.1 `test_capacity_legs.py`: drop `CAPACITY`; the pull request and merge group cases expect
  `leg_line(<leg name>, next_step(Leg(REPOSITORY, RUN_ID, 1, event, head_branch), now)) + "\n"`, and keep the POST and
  `pr comment 608` assertions. Verify: the file's tests pass.
- [x] 1.2 `test_check_result.py` and `test_check_result_integration.py`: expect `result_problem("the legs'", ...)` and
  `NO_RUNNER`. Verify: both files' tests pass.
- [x] 1.3 `test_check_activation.py`: `HOOKS_PATH` and `hooks_activated(<before>)`. Verify: its tests pass.
- [x] 1.4 `test_size_limits_integration.py`: `size_problem(...)`. Verify: its tests pass.
- [x] 1.5 `test_check_scope.py`: the `CheckPathsError` text from `check_paths(<the same declaration>)`. Verify: its
  tests pass.
- [x] 1.6 `test_guard_pytest_workers.py`: expected lines from `report_text(tag_violations(...))`, matched exactly.
  Verify: its tests pass, parallel and one-process.
- [x] 1.7 `test_openspec_pinned.py`: the validated, failing and unreadable-report cases expect
  `openspec_strict(...)`'s notes and decision text, and the failing case its rule and `refused`. Verify: its tests
  pass.

## 2. Done when

- [x] 2.1 The `delivered-wording` rule, run over every troupe test file, names none. Verify: `wording_copies` over
  `git ls-files` returns nothing, and the commit's hook prints no `delivered-wording` warning.
- [x] 2.2 A delivery-preview replay with `next_step` reworded passes. Verify: in a throwaway local clone of
  troupe-run/infrastructure at origin/main, with `next_step`'s sentences reworded and uncommitted,
  `uv run --no-config --no-project --python 3.15 scripts/delivery_preview.py run --target troupe --target-dir
  <this worktree>` passes.
- [x] 2.3 The same replay with every sentence these tests now build reworded at once (`next_step`, `result_problem`,
  `hooks_activated`, `size_problem`, `tag_violations`, the check-paths wildcard error, `openspec_strict` and
  `openspec_refusal`) passes, so the class is covered and not only `next_step`. Both replays passed (1541 passed,
  2 skipped). With the same rewording, main's versions of the eight files fail 21 tests and these pass 86.
- [x] 2.4 `uv run scripts/check.py --delivery` passes.
- [x] 2.5 `uv run scripts/check.py` passes, with the orchestrator's slot (the commit's guard runs it).

## Workflow follow-up

- Open the pull request as a draft, `test(guard): build delivered wording from the delivered scripts`, closing #940.
- Archive the change by amending the last commit once the review is clean.
