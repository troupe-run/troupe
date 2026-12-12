# Tasks

## 1. Record the timeout from a first tool step

- [x] 1.1 A unit test, on `tests/resumetesting.py`'s files theatre: a flow of `wait` then the actor `writer`,
  performed with `--timeout 3h`, records `timeout` 10800 in `Performance.Started`, and resumed once the wait is due,
  readies `writer`'s step with a run timeout of 10800 seconds, source `flag`. Verify: it fails on main, for the
  missing `timeout`.
- [x] 1.2 Pass the performance's timeout where a tool's first step records the performance's start. Verify: 1.1's
  test passes, and `tests/integration/test_perform_run_limits.py` and the resume unit tests still pass.

## 2. Checking it

- [x] 2.1 With the slot, `uv run scripts/check.py` passes (the commit's hook runs it).

## Workflow follow-up

- Archive on the branch before merging (it adds the scenario to `openspec/specs/run-limits/spec.md`). The PR says
  "Closes #761".
