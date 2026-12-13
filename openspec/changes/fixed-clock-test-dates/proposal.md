# Proposal

## Why

`test_flows_question_timeouts.py::test_a_recommendation_that_no_longer_fits_after_the_deadline_fails_the_step` sets a
flow whose ask recommends the date `2026-12-12` under a `"min": "today"` bound. Setting a flow checks a tool step's
inputs against the wall clock (`troupe.core.client.session.utc_now`, read in `config/tool_steps.py`), while the
test's harness clock is fixed at 2026-12-11. From 2026-12-13 the wall clock is past the date, so setting the flow is
refused and the test fails on main: every full check, every worker's commit and every CI leg (troupe-run/troupe#768).
A test must not depend on what day it runs.

## What Changes

- The test holds the clock that setting the flow reads at its own `NOW`, so the recommendation fits when the flow is
  set and stops fitting at the resume two days later, whatever today is. The date it recommends doesn't change.
- Every other test that hard-codes a date or time that reaches a wall-clock read is fixed the same way (the sweep is
  recorded in tasks.md).

No product behaviour changes: only tests.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None: no spec-level behaviour changes, so the change sets `skip_specs: true`.

## Impact

- `packages/troupe/tests/integration/test_flows_question_timeouts.py`, and any other test the sweep finds.
