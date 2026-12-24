# Tasks

Each fix's proof is a scratch patch, never committed: the planted stall fails the old test and passes the new one,
and the planted bug fails the new one. A row whose stall never fails comes off the list with a note here and in the
PR body. Helpers run single-process pytest, one file at a time.

## 1. The shared allowance (design D1)

- [x] 1.1 `read_allowance()` in core's `core_allowance` (which `storetesting` re-exports), each runner plugin's
  harness that waits, and `scripts/tests/allowance_shared.py`. `WITHIN`, the harnesses' `TIMEOUT` and
  `ANSWERED_WITHIN` come from it.
  Verify: the suites' tests pass with the variable unset and with `TROUPE_TEST_ALLOWANCE=45`
- [x] 1.2 `scripts/tests/workspace/unit/test_test_allowance.py`: every copy has the same source, gives the same
  answer to the same inputs, refuses a bad value naming the variable, and is called at its module's import.
  Verify: it passes, and fails with one copy edited
- [x] 1.3 contributing/testing.md documents the allowance next to the load rule, and that the check never raises it by
  itself. Verify: the docs gates pass

## 2. #928: the install check's retry counts (design D2)

- [x] 2.1 `_uv_retries` and `_assert_uv_retried` in `test_install_check_integration.py`, used by the
  `UV_HTTP_RETRIES=1` and `=3` tests. Verify: both pass. With a lost first connection planted in `local_index`, the
  old tests fail (`1 == 2`, `3 == 4`) and the new ones pass. With the check ignoring the caller's `UV_HTTP_RETRIES`,
  the new ones fail ("uv made 6 retries, not 1")

## 3. A product fix: stopping announces before it fails (design D7)

- [x] 3.1 `_Subscription.join` announces on the failing pass if it hasn't yet. A new test plants a first look after the
  bound and asserts the announcement, then the error (specs/event-store). Verify: the new test fails without the fix
  and passes with it
- [x] 3.2 R13: the existing test asserts announced once and failed within 0.5 s plus the allowance, and keeps
  `timing_sensitive` only if its result can still turn on load. Verify: with a 0.5 s stall at the top of `join`'s loop,
  the old test fails and the new one passes; with `announced = True` dropped, the new test fails

## 4. A scripted-runner step: wait for a file (design D6)

- [x] 4.1 `waitForFile` in `script.py`, the runner and the options schema; a relative path is refused. The runner's
  docs say it's for tests (specs/scripted-runner). So is `writeTime`, for N11. Verify: the scripted runner's tests,
  with new ones for each scenario
- [x] 4.2 R10: the Ctrl-C test uses the step with the grace at the allowance, and loses its marker. Verify: with
  6 s between the presses, the old test fails (3 s still passed it) and the new one passes; with the second press's text
  removed, it fails

## 5. Rows R1–R22 and the openai row (design D3–D5, D8–D11)

- [x] 5.1 R1 watch close: `watched_delays` over waits observed to have started, `min < BOUND`
- [x] 5.2 R2, R3 ollama close: the error's cause isn't a timeout, `delay=math.inf`, the client's idle at the allowance
- [x] 5.3 R4 probe race: the fake clock and handshake (D9)
- [x] 5.4 R5 start-up look: `heard.wait(WITHIN)`, with the poll and check past it
- [x] 5.5 R6 deadlines: `_SLACK` stays (load can't fail it); the `< 10` becomes "every bounded wait was woken"
- [x] 5.6 R7, R8 config lock: the holder waits for the test's line, which the announce sends
- [x] 5.7 R9: split (D5)
- [x] 5.8 R11, R20, N13: the gated clock (D4)
- [x] 5.9 R12 drain thread: no bounded wait timed out, nothing announced
- [x] 5.10 R14 stop during a delivery: `stop_timeout=WITHIN`, wait on `join` being entered, order recorded
- [x] 5.11 R15 late report: wrap `_reports_late`, wait on its result
- [x] 5.12 R16: the looks, not the clock (D8)
- [x] 5.13 R17 lock already held: `announce_after=0`, no wait announced
- [x] 5.14 R18 durations: parse the slowest duration, assert at least 0.3 s
- [x] 5.15 R19 stall dump: a void run (a test past the limit) is run again within the allowance; a dump with every
  test under the limit fails at once
- [x] 5.16 R21 ollama fake: `CLOSE_SEEN_WITHIN` and the joins from the allowance, `delay=math.inf`
- [x] 5.17 R22 handler threads: join this test's own threads within the allowance; the ollama silent server's timeout
  shown by the request's own timeout and the error's cause
- [x] 5.18 The openai row and every harness's per-line wait: the allowance, and a failure naming what it was waiting
  for (D11)

Each task's verify: the module passes; the stall named in the PR body's table fails the old test and passes the new
one; the planted bug fails the new one.

## 6. The second sweep's candidates N1–N21 (design D3, D4, D10, D12)

- [x] 6.1 Each is planted first. One that fails under its stall is fixed by its kind and proven as in 5. One that never
  fails is noted here as dropped. Verify: the PR body's table has every N row, fixed or dropped with its reason.
  Fixed: N1–N4, N5 (5 test_run_host tests, `SHORT`, `QUICK_SILENCE`), N6–N8, N10 (`LIMITS`), N11, N12, N14–N21.
  Kept: N9, by D12. Dropped, passing under their stall: N5's other 9 test_run_host tests and
  `test_event_payloads.py:138` (no time bound there); N10's init test. N5's four silent-fake start-timeout tests wait
  for the grace's kill, which is their subject. The runtesting default `LIMITS` tests are #935's (runtesting.py is
  #910's).

## 7. Finish

- [ ] 7.1 #888's body is updated: each row fixed or dropped, with the reason, and the new rows added.
  Verify: `gh issue view 888`
- [ ] 7.2 A flake hunt over the changed modules at `--load 2`, under the slot. Verify: no failure, reported in the
  PR body
