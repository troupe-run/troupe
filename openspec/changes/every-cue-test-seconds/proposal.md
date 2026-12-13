# Proposal

## Why

`test_user_docs_every_cue_integration.py::test_the_every_cue_page_runs_as_written_and_every_line_it_shows_was_printed_in_order`
failed in the merge queue on macOS (troupe-run/troupe#776) with `timedelta(seconds=899) == timedelta(seconds=900)`.
It checks reviewer's 15-minute wait by measuring from the time the pause was recorded to the time the wait is due.
These are two reads of the clock. The tool reads it as it asks, drops the milliseconds and adds the wait. The pause
is recorded a moment later, with its milliseconds. The test dropped the recorded time's milliseconds, which covers
rounding within one second but not a later read that crosses into the next second. Then the span is 899 s. The test
is on main, so it can fail any pull request's checks or queue run.

## What Changes

- The test checks each wait to the precision the page shows. The due time is at most the wait after the pause was
  recorded, never over, and short of it by less than 5 seconds: the second dropped and the moment between the two
  reads. So the wait's length is still pinned to within a few seconds: a 9m01s wait doesn't pass as 10 minutes.
- The test's other time comparison, the 10-minute wait step, has the same two reads, so it's checked the same way.

No product behaviour changes: only a test.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None: no spec-level behaviour changes, so the change sets `skip_specs: true`.

## Impact

- `packages/troupe/tests/integration/test_user_docs_every_cue_integration.py`.
