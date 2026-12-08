# Tasks

## 1. Accept both wordings

- [x] 1.1 In `scripts/tests/unit/test_capacity_legs.py`, rename the merge-group lost-leg test to say it accepts either wording and assert the printed line is one of the two exact strings (design D1, D2); verify it passes on `main`'s `runner_capacity.py` with `uv run pytest scripts/tests/unit/test_capacity_legs.py`
- [x] 1.2 Verify the test passes against #539's `scripts/runner_capacity.py` (fetched from its branch into a scratch copy, run there) and fails on a third wording
- [x] 1.3 `uv run scripts/check.py` passes (with the full-check slot)

## Workflow follow-up

- After merge, re-run the failed `delivery preview (troupe)` on troupe-run/infrastructure#539 and check it passes.
- Once #539 is applied to troupe, drop the old wording from the test (follow-up issue).
