# Tasks

## 1. The every-cue test

- [x] 1.1 Replace `_span`, which dropped the recorded time's milliseconds and compared for equality, with `_waits`.
  It accepts a due time at most the wait after the recorded pause and short of it by less than `MOMENT` (5 seconds), never over.
  Use it for both of the test's time comparisons: the wait step's 10 minutes and reviewer's own 15. Verify: the test
  passes. `_waits` accepts the issue's `2026-12-13T08:41:18.011Z` to `08:56:17` as 15 minutes, which `_span` read as
  899 s. It rejects a 10-minute span read as 15, a due time later than the wait, and one
  6 seconds short.

## 2. Check

- [x] 2.1 `uv run scripts/check.py` passes in full, with the slot, through the commit's guard. Verify: the commit
  lands.
