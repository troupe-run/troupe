# Tasks

## 1. check_result uses the shared results

- [x] 1.1 Confirm the delivered `scripts/runner_capacity.py` on `main` (b630cf27) has `RESULTS` with `abandoned` and
  `result_problem`, and verify with `git log -1 origin/main -- scripts/runner_capacity.py` and a grep
- [x] 1.2 In `scripts/check_result.py`, import `runner_capacity`, drop `RESULTS`, and return
  `result_problem("the legs'", legs)` for every result but `success` and `skipped` (design D1, D2); update the module
  docstring. Verify with `uv run scripts/check_result.py abandoned success full`, which fails naming no runner
- [x] 1.3 In `scripts/tests/unit/test_check_result.py`, cover `abandoned` (no runner, not unknown), `cancelled`,
  `failure`, `timed_out` and an empty value (named, with the known list), and keep `neutral` and `Success` refused
  (design D3); verify with `uv run pytest scripts/tests/unit/test_check_result.py scripts/tests/integration/test_check_result_integration.py`
- [x] 1.4 Run `scripts/check.py` on the commit, and verify it passes (the guard's commit check, scoped to
  `openspec` and `scripts` by `check-paths.toml`)

## Workflow follow-up

- Archive the change in the last implementation commit once the review is clean.
- After the merge, check troupe#892 closed and its card says Done, and that troupe-run/infrastructure#581 closed by
  the sub-issue rule and its card says Done.
