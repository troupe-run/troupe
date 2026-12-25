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
waiting on purpose (a test that sets its own silence) or hung. `REAL_RUNNER_LIMITS`' 60 s start and 120 s run
become `2 × WITHIN` and `4 × WITHIN` (D4's last item), the same at the default, and its grace becomes `WITHIN`. Its
silence follows `LIMITS`' to `WITHIN`: its one test reads no notice, so this only keeps the two from differing for no
reason.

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

### D4. Bounds of the same kind outside run limits (coordinator decision, 2026-12-25, scope option A)

The sweep found fixed bounds on steps a test doesn't control in suites that don't use run limits. Each takes its
suite's own reader of the allowance, so no new copy of `read_allowance` is needed: `claude_harness.TIMEOUT`,
`openai_harness.TIMEOUT`, `allowance_shared.ALLOWANCE`.

- claude-code's process-stop tests: `MARGIN` (a child starting; its exit and reap after the signal). The children
  sleep `3 × TIMEOUT` (`HELD`), not 60 s, so a stop that waits for the child still fails whatever the allowance.
  `STOP_GRACE` is the subject and stays.
- openai's fake endpoint: `CLOSE_SEEN_WITHIN` and `GATE_PASSED_WITHIN`.
- scripts: stop_tree's `GONE_WITHIN`, quiet_servers' generated `READ_WITHIN` (set from the outer test, so the
  generated project needs no reader), flake_hunt's `gone_within` (the allowance by default, its five fixed calls
  dropped), `LOAD_GONE_WITHIN`, `STOP_MARGIN`, the hung-rounds test's slack and `ROUND_START_ALLOWANCE`, and
  flake_campaign's `STOP_MARGIN`.
- store-text's library suite: `THREADS_END_SECONDS` (from `core_allowance`, which is standard library only).
- Hang guards fixed at the allowance's default of 30 s, which fire first when it's raised: flake_campaign's
  `STOP_SEEN_WITHIN`, `EXIT_BOUND_SECONDS`, `claude_stand_in.TIMEOUT`, `CHILD_LINE_SECONDS`, `STALL_ALLOWANCE`,
  `WAIT_LIMIT`, `INPUT_OPEN_LIMIT` and `STOP_TREE_WITHIN`. Each is checked by value: a workspace test imports its
  module at a raised allowance and asserts it reads it, so a hand-written 30 can't come back.
- claude_harness: `STAND_IN_EXIT_SECONDS`. `stand_in_left_running` returns as soon as the stand-in is gone, so a
  passing run doesn't wait for it.

- Literal hang guards (the follow-up review's nit, then a grep for `timeout=<n>`, `+ <n>`, `join(<n>)`,
  `wait(<n>)` and default arguments over every suite; coordinator decision, 2026-12-25, option A). About 100
  timeouts, deadlines and joins of 3–30 s written as numbers, on a step the test doesn't control: a child starting
  or exiting, an uncontested lock, a thread or fake answering, a client's timeout against a fake. Each takes its
  suite's reader (`mistralrs_harness.TIMEOUT` and `ollama_harness.TIMEOUT` as well). Code handed to a child gets the
  value interpolated, as `READ_WITHIN` does. `EXITS_WHEN_TOLD`'s own deadline becomes half the allowance, so it stays
  inside `EXIT_BOUND_SECONDS`, and `_OVERFLOWS` gives up after the allowance, inside its case's timeout. What stays
  a number is the value under test: `_early_grandparent`'s 3 s (its clock is gated), the 0.3–1 s timeouts tests
  expect to expire, the lock-wait units' values (a stand-in clock), the conformance unit's `LIMITS` (an in-memory
  stage), dates, and the live mistral.rs test's grace. `contributing/testing.md` now says it as a rule with an
  example, so review can hold new code to it. It isn't a lint: the subject values would need an allow-list.
- Bounds of 60 s and more (the review of the archive push; coordinator decision, 2026-12-25, option B). They were
  kept as already past the allowance, but a raised allowance passed them, so `TROUPE_TEST_ALLOWANCE=120` didn't give
  every wait 120 s as `contributing/testing.md` says. Each is now a multiple of its suite's reader, the same value at
  the default: 60 s is `2 × WITHIN`, 120 s `4 ×`, 180 s `6 ×`, 300 s `10 ×`, 600 s `20 ×`. That covers about 50
  literals (end-to-end runs, CLI runs, child processes, joins) and the named constants `OS_REPORT_WITHIN`,
  `SLOW_STRETCH_SECONDS`, `OVERDUE_WITHIN`, `REAL_RUNNER_LIMITS`' start and run, mistral.rs' `READ_TIMEOUT_SECONDS`,
  `STARTED_WITHIN`, both `HUNT_ROUND_WITHIN`s, `HUNT_START_WITHIN`, `CAMPAIGN_START_WITHIN` and
  `CAMPAIGN_RUN_WITHIN`, each checked by value. What stays a number: the opt-in live tests' run timeouts (a real
  model's pace, not load), unit values asserted as data, store-text's 60 s poll and check intervals (set long so
  they never fire, not a wait), `perform_child`'s `BLOCK_SECONDS` (a sleep the test kills) and check_parallel's
  unit constants (its subject). An upper bound on elapsed time is a hang guard too: `test_claude_code_version_check`'s
  30 s and 20 s, `test_stop_tree`'s 30 s and 45 s and `test_run_host`'s 15 s each take their reader, and where the
  bound tells a stand-in's 60 s sleep from the step stopping on time, the sleep is twice the reader, so the two stay
  apart at any allowance.

Two need a choice first, and go to troupe#945 with the analysis. Ollama's `AFTER_DEADLINE` exists to tell one shared
deadline from two, which the allowance can't. stop_tree's `EACH_WITHIN` is the subject of `run_with_progress`, and
also bounds the first line's start. flake_campaign's `STACKS_WITHIN` only bounds collecting diagnostics on a path that
has already failed, so it stays.

### D5. The coordinator's two conditions

- Every test that asserts on `run.silent`, or counts events, on a `Harness` that doesn't set `silence_announce` is
  listed in tasks.md and the PR. Raising silence can only remove a `run.silent` a stall caused, so such a test passes
  as before unless it *needed* a silence notice within 10 s; any that does sets its own.
- The slowest 20 durations (`--durations=20`) of the changed modules are recorded before and after; a passing run
  must not grow. A test whose runner doesn't honour the stop (so waits out the grace) would show here, and sets its
  own short grace as the subject, as `FAST`'s docstring says.

## Risks / Trade-offs

- [A real hang takes up to the allowance to report, not 2 s] → only on failure, as for every allowance bound.
- [A test that waited for the kill at 2 s now waits 30 s] → D5's durations comparison finds it; it sets its own grace.
