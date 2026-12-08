# Tasks

## 1. Tests (design D1)

- [x] 1.1 In `tests/unit/test_config_files.py`, test `refuse` with two unknown files, two merged files and two other
  refused files, each asserting code, whole problem, whole fix, `path` and `details`; and that merged files are
  refused before other refused files. Verify: the file passes.

## 2. Checking it

- [x] 2.1 With the orchestrator's slot, a local mutation run of `refuse` only
  (`troupe.core.config.projection.x_refuse__mutmut_*`, unit tests): none of #712's 15 survivors survives. Verify: the
  run's survivors list, recorded on the PR.
- [x] 2.2 With the slot, `uv run scripts/check.py` passes.

## Workflow follow-up

- Archive on the branch before merging; after the merge, check #712 closed and its card says Done.
