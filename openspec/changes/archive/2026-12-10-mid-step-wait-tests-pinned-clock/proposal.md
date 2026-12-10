# Proposal

## Why

troupe-run/troupe#742: two mid-step wait tests fail whenever they run within a wait's length of the reader's
midnight:

- `packages/troupe/tests/integration/test_mid_step_pause.py`,
  `test_performing_an_actor_that_waits_mid_step_records_its_pause_and_exits_4`
- `packages/troupe/tests/integration/test_mid_step_resume.py`,
  `test_status_shows_tester_called_wait_and_its_cue_names_the_actor`

Both have tester wait 15 minutes, then expect perform's (or status's) wait line to show a bare `HH:MM`. That line
shows the time alone only when the wait ends on the reader's day, and with its date otherwise (pause-and-resume
D11), which is right. Both the wait's end and the reader's day come from the real clock, so between 23:45 and 00:00
in the machine's zone the line reads `waiting until 2026-12-10 00:05.` and both tests fail. CI on troupe#740 ran at
about 23:50 UTC and failed on every leg. Running the two tests on `main` with `TZ=ZZZ+07:48` at 07:43 UTC (local
23:55) reproduces both failures.

## What Changes

- The two tests pin both clocks the line depends on: the session clock the command line hands the core, which the
  wait's end is set from, and the reader's clock the line is rendered against. The wait then ends at a fixed instant
  on a fixed day, so the tests mean the same thing at every hour, in every machine zone.
- A new case runs just before midnight UTC, so the dated form (`waiting until 2026-12-12 00:05.`) is checked on
  purpose rather than by the time of day the suite happens to run.
- A sweep of the other wait and time-limit tests found none with the same assumption: every other test of a
  rendered wait or deadline passes a fixed `now`, and the rest check only the line's start. Nothing else changes.
- No runtime code changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The behaviour these tests check (perform and status show a waiting run's cue, with the date when the wait
ends on another day) is unchanged. The change sets `skip_specs: true`.

## Impact

- Two test files, and a small shared fixture they use. No runtime code, no spec.
- Closes troupe-run/troupe#742.
