# Proposal

## Why

troupe-run/troupe#731: two tests in `packages/troupe/tests/integration/test_flows_ask.py` fail now and then with
`flows.review.steps: step 1 (ask)'s with.recommendation.answer is out of range: it takes a date at least today (…)`:

- `test_a_recommendation_that_no_longer_fits_fails_the_step_and_the_performance`
- `test_a_stale_last_ask_after_an_actor_lands_nothing_and_leaves_the_work_unsettled`

The issue suspected a mix of local and UTC dates. The code doesn't mix them. Setting a flow checks an ask's
recommendation against `utc_now()` in UTC (`core/config/tool_steps.py`), and the ask checks it again, when it's
asked, in the session's zone, which the test pins to UTC. Under `TZ=Pacific/Kiritimati` (UTC+14, a day ahead of UTC
when checked) both tests pass on `main`.

The test is the cause. It reads `TODAY = datetime.now(UTC).date()` once, when the module is imported, but the flow is
set later, by the real clock. When a run crosses 00:00 UTC between collecting the tests and running these two, which
a full check of several minutes can do, `TODAY` is yesterday by the time the flow is set, and setting it is refused.
The issue's run fits this: it ran at 2026-12-08 23:58 UTC, and the refusal names 2026-12-09. Moving the set-time clock
one day past the import-time `TODAY` reproduces the issue's error exactly. That it ran at 09:58 in Sydney was a
coincidence.

## What Changes

- `packages/troupe/tests/integration/test_flows_ask.py`: the two stale-recommendation tests pin the clock that
  setting a flow reads, so "today" is the fixed `NOW`'s date, and the question is asked a day after it. `TODAY`
  comes from `NOW`, not the real clock, and its docstring says so. The tests then read no real clock or zone, so
  they mean the same thing at every hour, in every zone.
- No runtime code changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The `questions` behaviour these tests check (a recommendation that fitted when the flow was set but has since
fallen outside a `today` bound fails the step and the performance) is unchanged. The change sets `skip_specs: true`.

## Impact

- One test file. No runtime code, no spec.
- Closes troupe-run/troupe#731.
