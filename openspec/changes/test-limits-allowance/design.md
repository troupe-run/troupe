# Design

## Context

See proposal.md, "Why". load-bound-flakes-sweep (archived 2026-12-25) set the pattern: a test waits on the event it's
about, and a bound on a step it doesn't control comes from `TROUPE_TEST_ALLOWANCE` (`core_allowance.WITHIN`, 30 s
unless set). Its N5 row left "the run_notices and perform_failed_audit tests on runtesting's default `LIMITS`" for
this change, which it found failing under a 3 s exit stall.

The scripted runner honours `shutdown`, `run/cancel` and end of input at once, wherever a step waits. So a longer
grace or start timeout costs a passing run nothing: the host waits for the runner, not for the limit.
`run_host_shared.FAST` already takes this view (30 s grace, 30 s start; #662).

## Goals / Non-Goals

**Goals:**

- No test outcome turns on a fixed run limit over a step the test doesn't control: a runner starting, exiting after
  shutdown or cancel, or staying quiet for less than its limit.
- A limit that is a test's subject (a 1 s run timeout, a 0.3 s silence, a step's `1s` timeout) stays, set on top of
  `LIMITS`, so it's visible as the subject.
- Each fix is shown to matter by a planted stall that fails the old test and passes the new one.

**Non-Goals:**

- No change to the product's limits or their defaults.
- Rows #941 already planted and dropped or kept (test_run_host's nine dropped `cancel_grace=2.0` tests, its four
  silent-fake start-timeout tests, N9, N10's init test) aren't reopened. They're listed as covered.

## Decisions

### D1. `LIMITS` from the allowance (coordinator decision, 2026-12-25, option A)

`LIMITS = RunLimits(start_timeout=WITHIN, cancel_grace=WITHIN, run_timeout=2 * WITHIN, silence_announce=WITHIN)`.
The run timeout is twice the allowance so a run that's merely slow ends by its own steps, not the timeout, as #941's
`SHORT` does. Silence goes to the allowance too: a runner quiet for longer than `WITHIN` on a scripted run is either
waiting on purpose (a test that sets its own silence) or hung. `REAL_RUNNER_LIMITS` keeps its 60 s start and 120 s
run (already above the allowance), and its grace becomes `WITHIN`. Its silence follows `LIMITS`' to `WITHIN`:
its one test reads no notice, so this only keeps the two from differing for no reason.

Alternatives: the grace alone (option B) leaves #355's start-timeout kind open on the same default; keeping the 10 s
silence (option C) keeps a bound load can exceed for no claim any test makes on it.

### D2. A site's subject goes on top of `LIMITS`

A test that hand-writes limits becomes `replace(LIMITS, <subject>=...)`, so the limits it doesn't test are the shared
ones and the one it does is named. `test_flows_exits_integration.py`'s `SHORT` is the same as `LIMITS` once D1 lands,
apart from silence, so it goes and its one test takes the default. `test_perform.py`'s outcome table's `base` becomes
`LIMITS`.

### D3. The plant: the stall load causes, per kind of bound

- **Grace** (runner exit after `shutdown` or `run/cancel`): a scratch patch in the runner that sleeps past the old
  grace before it exits (the scripted runner's `shutdown` and cancel branches, or the real runner or stand-in the test
  starts). Old fails `run.unclean-exit` or killed; new passes.
- **Start timeout**: a sleep before the runner answers `initialize`, past the old start.
- **Silence**: a pause in a step that's shorter than the new silence and longer than the old.

A plant is a scratch patch, never committed, and reverted before the next. A site whose plant never fails is listed
with why (tasks.md and the PR body).

### D4. The coordinator's two conditions

- Every test that asserts on `run.silent`, or counts events, on a `Harness` that doesn't set `silence_announce` is
  listed in tasks.md and the PR. Raising silence can only remove a `run.silent` a stall caused, so such a test passes
  as before unless it *needed* a silence notice within 10 s; any that does sets its own.
- The slowest 20 durations (`--durations=20`) of the changed modules are recorded before and after; a passing run
  must not grow. A test whose runner doesn't honour the stop (so waits out the grace) would show here, and sets its
  own short grace as the subject, as `FAST`'s docstring says.

## Risks / Trade-offs

- [A real hang takes up to the allowance to report, not 2 s] → only on failure, as for every allowance bound.
- [A test that waited for the kill at 2 s now waits 30 s] → D4's durations comparison finds it; it sets its own grace.
