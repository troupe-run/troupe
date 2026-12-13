# Proposal

## Why

Three flaky tests cost the merge queue three runs on 2026-12-13 (owner decision: hunt them now). Each needs its cause
found and named, then a fix by kind that makes the test wait on the real condition, proven by the same stress before
and after:

- troupe#775: `test_another_processs_events_each_reach_a_listener_the_fastest_under_the_bound` (troupe-store-text)
  heard no delivery within 30 s, in a local full check on macOS at a 1-minute load of about 34.
- troupe#777: `test_standard_error_held_open_after_the_runner_exits_is_read_for_its_cancel_grace_only` (run host)
  passed its assertions, then raised `PermissionError: [WinError 5] Access is denied` in its cleanup, on Windows in
  the merge queue.
- troupe#779: `test_a_claim_on_a_lease_locked_by_an_ended_holder_is_refused_naming_it` (performance lease) got
  `performance.running` where it expects `performance.lock-held`, on Windows in the merge queue.

## What Changes

- Each test's cause, as "what races with what", goes in design.md, with the evidence that confirms it.
- #777 and #779 share a kind: **a test acts on a pid it doesn't hold**. On Windows a pid names its process only while
  some handle to that process is open. After that the pid is free to be reused, and a process that is mid-exit
  refuses `TerminateProcess` with Access denied. The fix goes once into shared test support: a test that needs an
  ended pid, or has to stop a process it learned only by pid, keeps a handle to it. Every test with the same
  exposure moves to it (`test_performance_lease.py`, `test_flows_races.py`, `test_run_queries.py`, `test_run_host.py`
  and any others the sweep finds).
- #775 is checked against load-flakes' recorded limit, where FSEvents goes silent for more than 30 s under heavy load.
  If that's confirmed, the watch-only tests stop timing the OS. They wait for the OS's own report of the change, then
  hold the store to its bound from that report, so a silent `fseventsd` is reported as the OS's and never as the
  store's.
- If a cause turns out to be troupe's behaviour rather than the test's, work on that cause stops and the owner is
  asked first. One candidate for #779 is the Windows namespace token, the boot time to the second, changing when the
  clock is adjusted.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None expected: the fixes are to tests and their shared support. If a cause proves to be product behaviour, the owner
decides first, and any spec delta is added then.

## Impact

- Tests: `packages/troupe/tests/integration/test_performance_lease.py`, `test_run_host.py`, `test_run_queries.py`,
  `test_flows_races.py`, `packages/troupe-store-text/tests/integration/test_processes.py`, and shared helpers under
  `packages/troupe/tests/`.
- No product code unless the owner decides a cause is a product bug.
- Evidence: local flake hunts (`scripts/flake_hunt.py --load 2`, under the slot) and repeated Windows CI legs, with
  the counts before and after.
