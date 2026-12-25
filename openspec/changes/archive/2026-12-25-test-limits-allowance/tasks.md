# Tasks

Each task's verify: the module passes; the stall the task names fails the old test and passes the new one (design D3).
The old test is run as a copy of `main`'s module beside the new one, under the same scratch plant, which is never
committed. A site whose stall never fails is noted here, with why, and in the PR body.

## 1. Before

- [x] 1.1 Record the slowest-20 durations of every module this change touches, on main, under the slot (design D5).
  Verify: the list is saved for the PR body (133 modules, 1901 passed in 6:17)

## 2. `LIMITS` (design D1, D2)

- [x] 2.1 `LIMITS` takes start, grace, run and silence from `WITHIN`, and `REAL_RUNNER_LIMITS`' grace (and silence)
  is `WITHIN`; their docstrings say why. Verify: with the scripted runner sleeping 3 s after answering `shutdown`,
  11 old tests fail (`test_run_notices` 3, `test_perform_failed_audit` 1, `test_perform` 7), and all 114 tests of
  those modules and 2.2–2.5's pass new. `perform_child.py` inherits `LIMITS`
- [x] 2.2 `test_flows_exits_integration.py`'s `SHORT` goes (its test takes `LIMITS`). Verify: the runner exit 3 s late
  fails 2 old tests (`..._valid_against_its_schema`, `..._second_run_names_its_step_...`); an 11 s start fails the
  step-timeout test; all pass new
- [x] 2.3 `test_perform.py`'s outcome table is `replace(LIMITS, ...)`. Verify: an 11 s start fails all 9 rows that
  don't set their own start; all 10 pass new
- [x] 2.4 `test_perform_failed_audit.py` is `replace(LIMITS, run_timeout=1.0)`. Verify: an 11 s start fails the
  timed-out test old (the runner is killed before it writes `notes.md`); new passes
- [x] 2.5 `test_event_payloads_integration.py`'s `quick` is `replace(LIMITS, silence_announce=0.3)`. Verify: an 11 s
  start fails it old (could-not-start, no retry notice); new passes
- [x] 2.6 The coordinator's condition (design D5): every test that asserts on `run.silent` sets its own silence:
  `QUICK_SILENCE` (test_run_notices, test_cli_runs), an actor's `silenceAnnounce` (test_perform_run_limits),
  `TROUPE_TEST_SILENCE_SECONDS` (perform_child), `quick` (2.5), or a hand-written record
  (`interrupted_with_a_notice`). None relied on the 10 s default. Event counts on a default `Harness` can only lose a
  `run.silent` a stall added. Verify: the list is here and in the PR body

- [x] 2.7 `test_resume_mid_step_fixture.py`: the fixture holds the limits the run recorded, which now follow the
  allowance. The test checks the recorded limits (in `started` and `paused.part`) against the limits the run was
  given, and compares the rest with the fixture, whose limits are what the default allowance records. Verify: it and
  `test_resume_mid_step_unit.py` pass at the default allowance and at `TROUPE_TEST_ALLOWANCE=45`; all 133 modules pass
  at 45 (1901 passed)

## 3. The sweep's other sites (design D3, D4)

- [x] 3.1 `test_interim_integration.py`: start, grace, run from `WITHIN`. Verify: the 3 s exit stall fails it old
  (grace 3 s); new passes, also under the 11 s start stall
- [x] 3.2 `test_runner_conformance_integration.py`: the six `10/10/30` limits of the real-runner checks are the
  module's `LIMITS`. Verify: with `exit_now` sleeping 11 s, all 6 fail old and pass new. `EXPIRING` stays: its fakes'
  checks fail by waiting its 1 s limits out, which load only lengthens, and they passed under the stall
- [x] 3.3 The host tests' 10 s graces (`test_anthropic_host`, `test_openai_host`, `test_ollama_host`,
  `test_claude_code_host`) are `WITHIN`; `test_claude_code_host`'s cancel test drops its `took < grace` clock (the
  ending, exited or killed, tells them apart, as #941's N16). Verify: with `exit_now` sleeping 11 s, 47 old tests
  across 3.2–3.4 fail; all 119 pass new
- [x] 3.4 `test_claude_fixtures.py`'s 3 s grace is `WITHIN`. Verify: in 3.3's run
- [x] 3.5 claude-code `test_claude_code_processes_integration.py`: `MARGIN` is `TIMEOUT`, and the children sleep
  `HELD = 3 × TIMEOUT`. Verify: the stop's reap 13 s (or 11 s after the kill) late fails both POSIX tests old; new
  passes
- [x] 3.6 openai `test_openai_fake_endpoint.py`: `CLOSE_SEEN_WITHIN` and `GATE_PASSED_WITHIN` are `TIMEOUT`. Verify:
  the fake noticing a close 6 s late and a gate 11 s late fail 4 old tests; new pass
- [x] 3.7 scripts: stop_tree's `GONE_WITHIN`, and flake_hunt's `gone_within` default and `LOAD_GONE_WITHIN`, are
  `ALLOWANCE`. Verify: `is_running` reading every pid as running for 13 s fails the stop_tree test and 3 flake_hunt
  tests old; new pass
- [x] 3.8 scripts: flake_hunt's `STOP_MARGIN` and hung-rounds slack are `ALLOWANCE`. Verify: the hunt sleeping 47 s
  after "stopping", and 21 s before a `--round-timeout` hunt starts, fail both old tests; new pass
- [x] 3.9 scripts: quiet_servers' generated `READ_WITHIN` is `ALLOWANCE`. Verify: the raising handler 11 s late fails
  5 old tests; all 10 pass new
- [x] 3.10 scripts: flake_campaign's `STOP_MARGIN` is `ALLOWANCE` (the same 30 s by default). Verify: with
  `TROUPE_TEST_ALLOWANCE=45` and the campaign sleeping 95 s after it starts stopping, old fails at 90 s; new passes
- [x] 3.11 A last grep of the test tree (`RunLimits(`, `cancel_grace`, `start_timeout`, and constants named `*WITHIN`,
  `*GRACE`, `*MARGIN`, `*TIMEOUT`) for any site not listed here or in #941's table. Verify: each is fixed above, or
  is troupe#945 (ollama `AFTER_DEADLINE`, stop_tree `EACH_WITHIN`), or stays: a subject (`STOP_GRACE`, `EXPIRING`,
  test_run_host's own short graces, which #941 planted), or diagnostic only (`STACKS_WITHIN`). The ones
  this grep first kept as already past the allowance (`STARTED_WITHIN`, `HUNT_START_WITHIN`, `OS_REPORT_WITHIN`,
  `OVERDUE_WITHIN` and the like) are multiples of it now (3.15)
- [x] 3.12 The review of #946, and a wider grep (constants named `*ALLOWANCE`, `*LIMIT`, `*BOUND`, `*WAIT`,
  `*SECONDS`, `*DELAY`, `*STALL`), found three more: flake_hunt's `ROUND_START_ALLOWANCE` (20 s), store-text's
  library suite `THREADS_END_SECONDS` (10 s) and claude_harness's `STAND_IN_EXIT_SECONDS` (5 s). Each is its suite's
  allowance. The stall test's passing run grows from 22 s to 32 s, since its round has to time out to be reported
  hung (coordinator decision, 2026-12-25, option A). Verify: the stuck test's module taking 25 s to import fails the
  old stall test (no stack) and passes the new one; a case thread ending 11 s late fails the old library-suite case
  and passes the new one; with `alive` true for 6 s, the claude-code runner tests error at teardown 34 times with 5 s
  and none with the allowance (the 3 tests that assert `not alive` at once fail under that plant either way, because
  of the plant itself)
- [x] 3.13 The follow-up review of #946 found flake_campaign's `STOP_SEEN_WITHIN` (30 s, the allowance's default),
  which fires before a raised allowance. It and seven more hang guards fixed at 30 s take their suite's allowance:
  `EXIT_BOUND_SECONDS` (platform_processes_shared), `claude_stand_in.TIMEOUT`, `CHILD_LINE_SECONDS`
  (event_service), `STALL_ALLOWANCE` (platform_locks), `WAIT_LIMIT` (platform_processes), `INPUT_OPEN_LIMIT`
  (scripted runner unit) and `STOP_TREE_WITHIN` (scripts conftest). Proved by value (coordinator decision,
  2026-12-25, option A): `test_allowance_bounds_integration.py` imports each module in a child process at
  `TROUPE_TEST_ALLOWANCE=45` and asserts each reads 45. Verify: it passes, and fails for each bound put back to
  `30.0`; with the allowance at 45 and the campaign's wait 35 s late, the old `STOP_SEEN_WITHIN` test fails at 30 s
  and the new one passes; every module that uses them passes at 45 and at the default
- [x] 3.14 The follow-up review's nit on literal hang guards, and the grep it led to (design D4, last item): every
  literal timeout, deadline or join of 3–30 s on a step the test doesn't control takes its suite's reader, and
  `contributing/testing.md` states the rule with an example. The next review found the same in positional and
  millisecond form (`claude_version`'s, ollama's `version`/`show`, Windows' `WaitForSingleObject`), so a script
  parsed every test file for literal timeouts in every form (keyword, positional, milliseconds, default argument,
  `monotonic() + N`, child code) down to 0.05 s, which found uncontested locks of 0.5–2 s and a 20 s run timeout on
  a passing run; each is fixed or listed as kept in the PR. Verify: lint passes; with the first lock the test
  process takes reading busy for 12 s, both old `test_performance_lease` tests fail (`LockTimeoutError` after 5.0 s)
  and both new ones pass; the 47 modules changed or using a changed helper, and the nine the final sweep changed,
  pass at the default and at `TROUPE_TEST_ALLOWANCE=45`
- [x] 3.15 The review of the archive push found the generated grandchild's outer 60 s timeout. Every bound of 60 s
  and more on a step the test doesn't control is a multiple of its suite's reader, the same at the default (design
  D4, last item); `test_allowance_bounds_integration.py` covers the named ones by their multiple. The review of that
  push found literal upper bounds on elapsed time beside the sweep, `test_claude_code_version_check`'s 30 s and
  20 s, and a search for that form found `test_stop_tree`'s 30 s and 45 s and `test_run_host`'s 15 s: each takes
  its reader, and a stand-in's 60 s sleep it tells apart is twice the reader. Verify: it passes, and fails for a
  named one put back to its number; the changed modules pass at the default and at
  `TROUPE_TEST_ALLOWANCE=45`. Ran: the bounds test passes (20), and fails for `storetesting.OS_REPORT_WITHIN` put
  back to 120.0 ("is 120.0 with TROUPE_TEST_ALLOWANCE=45, not 4 times it"); the changed modules and the users of
  the changed names (73 files, 914 tests, 6 skipped) pass at the default and at 45; and the three modules
  of the elapsed bounds pass at both (16, 117 and 4)

## 4. Finish

- [x] 4.1 The slowest-20 durations after, compared with 1.1 in the PR body. Verify: no passing test grew (the same 20
  within a second each; 6:11 overall against 6:17)
- [x] 4.2 A flake hunt over the changed modules at `--load 2`, under the slot. Verify: no failure, reported in the PR
  body (the 13 changed troupe modules, 218 tests: 2 workers × 3 rounds, 6 rounds ran, 0 failed)
