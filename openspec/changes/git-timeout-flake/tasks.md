# Tasks

## 1. A child's start is bounded and shows its state (design D2–D4)

- [ ] 1.1 Write the differential tests first: a child that never starts (`TROUPE_TEST_STOP=never`) and a child whose
  theatre isn't a repository. Run the never-starts test against the current `Child` under an outer bound and record
  that it blocks.
- [ ] 1.2 `perform_child.py`: add `TROUPE_TEST_STOP=never`, and dump the child's stack after
  `TROUPE_TEST_START_WITHIN` seconds unless it has announced (`faulthandler.dump_traceback_later`, cancelled in
  `announce`).
- [ ] 1.3 `run_queries_shared.Child`: send stderr to a temporary file, read the first line on a thread bounded by
  `START_WITHIN` plus the grace, and on a miss fail with the exit status and stderr (killing a child that's still
  running). Both differential tests pass, and the never-starts test fails within its bound.

## 2. The git read limit is a hang guard (design D1, owner decision pending)

- [ ] 2.1 Apply the owner's choice. For A: `GIT_TIMEOUT_SECONDS = 60.0`, with its docstring saying why. Update any
  test, doc or spec text that cites the 10 s default.
- [ ] 2.2 A test for the scenario "A slow git call is waited for": a stub git that sleeps past 10 s but under the
  limit (with a test-sized limit and stall, so it runs in seconds), and the adapter returns git's answer.

## 3. Check

- [ ] 3.1 Full `uv run scripts/check.py` in a slot agreed with the orchestrator. Save the log to a scratch file.
- [ ] 3.2 Run the affected run-query tests under `scripts/flake_hunt.py --load 2` and record the result in the PR.
