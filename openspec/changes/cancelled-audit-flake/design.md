# Design

## Context

See proposal.md, "Why", for the race. These are the relevant facts:

- `run_actor`'s watchdog (`troupe/core/runners/host.py`) starts after `run/start` is answered. Once the caller's
  `cancel` event is set (or `run_timeout` passes), it sends `run/cancel` and schedules `kill_after_grace`.
- The scripted runner (`troupe_runner_scripted/runner.py`, `serve`) plays every step that doesn't wait back to back,
  and reads troupe's messages only in `wait`, `hang`, a replay's delays and after the last step. So a script's
  `writeFile`, `transcript` and `event` steps before a `hang` always come before it reads `run/cancel`. The only
  thing that can stop them is the host's kill after `cancel_grace`.
- `run_host_shared.FAST = RunLimits(cancel_grace=2.0, start_timeout=30.0)` is the default for every `_run` in
  `test_run_host.py` and `test_run_host_unit.py`.

## Goals / Non-Goals

**Goals:**
- A `FAST` test that cancels or times out a run sees every step before the `hang` take effect, however long the
  machine stalls the runner, within a bound.
- A test that fails with the old limits, in the way the CI failure did.

**Non-Goals:**
- Changing the host, the scripted runner or `RunLimits`' production defaults. The behaviour is correct: an audit
  of a runner killed before it wrote anything finds nothing.
- The tests that check the kill (`ignore-cancel-with-child`, a runner that ignores shutdown) set their own
  `cancel_grace` and are unchanged.

## Decisions

**D1. Raise `FAST.cancel_grace` to 30 s, where the race starts, not per test.** The race is a property of `FAST`
with the scripted runner, not of one test: every `FAST` test that relies on the steps before its `hang` is
exposed. That's the audit tests, the cancelled-transcript test, and the cancelled-by-caller test's `EXITED`. A
long grace removes it for all of them. 30 s matches `FAST.start_timeout`, the bound the harness already gives a slow
runner. Measured on this branch: with `cancel_grace=30.0`, all 114 tests in the two files pass, and none gets slower.
No `FAST` test waits out the grace, because the runner honours the cancel as soon as it reads it.

*Alternatives:* (a) Cancel from the test only once the file exists. That fixes the cancelled audit test alone: a
timeout can't be triggered from outside, and the transcript and `EXITED` tests would each need their own trigger.
(b) Raise the grace only in the two audit tests. That leaves the same race in the other two.

**D2. The regression test stalls the real runner, unresponsively, before each write.** The test parametrizes the
cancelled-run and timed-out-run audit tests over the plain scripted runner and a "stalled" one. The stalled runner
starts `troupe_runner_scripted` through `runpy`, with `pathlib.Path.write_bytes` wrapped to sleep 3.5 s first. A
`wait` step wouldn't reproduce the race, because a wait reads messages and the runner would honour the cancel at
once. Sleeping inside the write is the forced interleaving of a loaded machine. The stall has to pass the latest
kill under the old limits: 2.0 s after the cancel, and 2.5 s after `run/start` for the timed-out test (its 0.5 s
limit plus the grace). A 2.5 s stall failed the cancelled case but only tied the timed-out one, which passed. At
3.5 s, with D1 reverted, both stalled cases fail with an empty audit, as on CI. The stall costs about 3.5 s for
each case. The timed-out test takes `FAST`'s grace, with its own `run_timeout`, not a grace of its own.

## Risks / Trade-offs

- [A future `FAST` test whose runner ignores the cancel waits 30 s, not 2 s] → It still ends, bounded. Tests that
  mean to check the kill set their own small `cancel_grace`, as the existing ones do, and `FAST`'s docstring says so.
- [A stall longer than 30 s] → Then the start would very likely miss `start_timeout` (30 s) too, and that already
  fails the test clearly.
