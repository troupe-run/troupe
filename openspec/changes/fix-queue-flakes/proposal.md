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
- #775 stops timing the OS (owner's decision of 2026-12-13). Its test waits for the OS's own report of each write on a
  raw watch of the same directory, up to 120 s, then holds the store to its 30 s bound from that report, so a silent
  `fseventsd` is reported as the OS's and never as the store's. The store's bounds are unchanged.
- troupe#783 is #775's kind in a raw watch's test: `test_a_change_made_while_nobody_waits_is_reported_by_the_next_wait_at_once`
  called a change "lost" when `fseventsd` was silent for 30 s. By kind (coordinator decision of 2026-12-14), every
  test that waits on the OS alone (the raw-watch tests, and the store's other watch-only tests) waits for the OS's own
  bound, 120 s, and fails naming the OS; the store's are held to 30 s from the OS's own report, as #775's is.
  troupe#798, following's watch-only test, is the same kind and is held to the OS's report the same way.
- troupe#780 (two answers at once refused `lock.already-held` on Windows) was hunted with the rest and didn't
  reproduce. It stays open: its test gains a test-only diagnostic that, if the refusal comes back, names the lock's
  path and every stack that took it (coordinator decision of 2026-12-14).
- If a cause turns out to be troupe's behaviour rather than the test's, work on that cause stops and the owner is
  asked first. One candidate for #779 is the Windows namespace token, the boot time to the second, changing when the
  clock is adjusted.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `event-store`: the scenario for another process's events reaching a listener measures the store's 30 s from the
  OS's own report of the append, on a watch independent of the store's, and names an OS silent for 120 s as the OS's
  (#775, owner's decision of 2026-12-13); so does the scenario for a text store's first write.
- `runs`: the scenario for following showing events as they are recorded sets the store's intervals past the test's
  length, holds following to 30 s from the OS's own report, and names an OS silent for 120 s as the OS's (#798).
- `platform`: the scenario for a change made between waits names an OS silent for 120 s as the OS's, not a lost
  change (#783, coordinator decision of 2026-12-14).
- In all three, an OS silent for 120 s on an independent witness watch as well skips the test naming the OS, and a
  change the witness heard but troupe missed still fails (owner decision of 2026-12-14, design D9).
- In all three, the fastest-delivery scenarios (a raw watch's appends, the store's listener, the port and following)
  time each delay from the OS reporting the write on that witness, not from the writer's return (troupe#800, #801;
  owner decision of 2026-12-15, design D10).

## Impact

- Tests: `packages/troupe/tests/integration/test_performance_lease.py`, `test_run_host.py`, `test_run_queries.py`,
  `test_flows_races.py`, `test_flows_answer.py`, `test_platform_watching_integration.py`, `unit/test_platform_watching.py`,
  `watch_child.py`, `storetesting.py`, `packages/troupe-store-text/tests/integration/test_processes.py`, and shared helpers under
  `packages/troupe/tests/`.
- No product code unless the owner decides a cause is a product bug.
- Evidence: local flake hunts (`scripts/flake_hunt.py --load 2`, under the slot) and repeated Windows CI legs, with
  the counts before and after.
