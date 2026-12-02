# Tasks

## 1. A child's start is bounded and shows its state (design D2–D4)

- [x] 1.1 Write the differential tests first: a child that never starts (`TROUPE_TEST_STOP=never`) and a child whose
  theatre isn't a repository. Run the never-starts test against the current `Child` under an outer bound and record
  that it blocks.
- [x] 1.2 `perform_child.py`: add `TROUPE_TEST_STOP=never`, and dump the child's stack after
  `TROUPE_TEST_START_WITHIN` seconds unless it has announced (`faulthandler.dump_traceback_later`, cancelled in
  `announce`).
- [x] 1.3 `run_queries_shared.Child`: read the first line on a thread bounded by `START_WITHIN + WITHIN`, and on a
  miss fail naming the exit status, with the child's stderr in the captured output (killing a child that's still
  running). Both differential tests pass, and the never-starts test fails within its bound.

## 2. The git read limit is a hang guard (design D1, owner decision 2026-12-02)

- [x] 2.1 `GIT_TIMEOUT_SECONDS = 60.0`, with its docstring saying why. Update any test, doc or spec text that cites
  the 10 s default, and the event-store design's claim that the limit can be overridden.
- [x] 2.2 A test for the scenario "A slow git call is waited for": a stub git that stalls 12 s (past the old 10 s) under
  the adapter's default limit, and the adapter returns git's answer. With the default put back to 10 s it fails.

## 3. Check

- [ ] 3.1 Full `uv run scripts/check.py` in a slot agreed with the orchestrator. Save the log to a scratch file.
- [ ] 3.2 Run the affected run-query tests under `scripts/flake_hunt.py --load 2` and record the result in the PR.
