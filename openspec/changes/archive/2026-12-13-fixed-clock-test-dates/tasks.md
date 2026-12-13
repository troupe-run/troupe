# Tasks

## 1. The expired test

- [x] 1.1 `test_a_recommendation_that_no_longer_fits_after_the_deadline_fails_the_step` holds
  `troupe.core.client.session.utc_now`, which setting the flow reads, at the test's `NOW`, so its `2026-12-12`
  recommendation fits when the flow is set on any date. Verify: `test_flows_question_timeouts.py` passes (17) on
  2026-12-13, where it failed before.

## 2. The sweep

- [x] 2.1 Sweep every test for a hard-coded date or time that reaches a wall-clock read. Found two more, both
  far-future literals that would flip in 2099: `test_flows_pause_end_to_end.py::test_perform_pauses_at_a_wait_until_in_the_zone_tz_names`
  (`2099-01-01T09:00`, read by `troupe perform` in its own process on the wall clock) and
  `test_cli_status_questions_unit.py::test_status_lists_a_question_before_a_gates_cue_a_wait_and_the_runs`
  (`UNTIL` in 2099, against `render._reader_now`'s wall clock). Judged safe: tests on a clocked harness or
  `pin_clock`, decider and value tests with an injected recording, render tests passing `now`, past wait-until
  literals that are only parsed, and tests computing today from the clock (midnight races, not expiry). Verify: the
  sweep's list is above.
- [x] 2.2 The subprocess test waits until 1 January next year, derived from the clock; the unit test holds the
  reader's clock at the pause. Verify: both pass, and the unit test fails with its clock set to 2100, so the pin is
  what decides it.

## 3. Check

- [x] 3.1 `uv run scripts/check.py` passes in full, with the slot, through the commit's guard. Verify: the commit
  lands.
