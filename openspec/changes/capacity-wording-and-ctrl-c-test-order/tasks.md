# Tasks

## 1. Capacity-legs test asserts only the delivered wording (#722)

- [ ] 1.1 In `scripts/tests/unit/test_capacity_legs.py`, rename the merge-group lost-leg test to `test_a_merge_groups_lost_leg_gives_the_re_queue_command_and_its_pr_is_told`, remove the transition comment, and assert the printed line equals #539's delivered line exactly (design D1); verify with `uv run pytest scripts/tests/unit/test_capacity_legs.py`
- [ ] 1.2 Verify the test fails on the pre-#539 wording: in a scratch copy, make `runner_capacity.py` print the old line and run the test against it

## 2. Ctrl-C perform test is independent of order (#723)

- [ ] 2.1 Before the fix, record the failure: run the test alone (`uv run pytest -q -p no:cacheprovider "tests/integration/test_cli_runs.py::test_each_ctrl_c_during_perform_announces_cancelling_and_counts_the_presses"` in `packages/troupe`) and see `KeyError: 'notices'`
- [ ] 2.2 In `packages/troupe/tests/integration/test_cli_runs.py`, call `configure(...)` before `monkeypatch.setattr(commands, "_call", call)`, with a comment saying why (design D2)
- [ ] 2.3 Verify the test passes alone, in its file (`tests/integration/test_cli_runs.py`), and listed ahead of its file in one run; and that it still fails if the stand-in's notices aren't printed (one `on_cancel` call dropped in a scratch copy of the file, then removed)

## 3. Check

- [ ] 3.1 `uv run scripts/check.py` passes (with the full-check slot)
