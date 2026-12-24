# Tasks: silence-counts-only-the-runner

## 1. The run host's silence clock

- [x] 1.1 Tests first, in `integration/test_run_host.py`, each failing on main: an audit whose `before()` takes past
  the threshold, with a prompt runner, raises no `run.silent`; an `on_event` that takes past the threshold, with a
  prompt runner, raises none. The existing `test_a_quiet_runner_is_announced_as_silent` passes unchanged, and a
  runner sending only transcript records past the threshold is announced (D2).
  Verify: run alone, single-process; the two new ones fail before 1.2 and pass after.
- [x] 1.2 `core/runners/silence.py`'s `SilenceClock` (D1, D3), used by `host.py`'s `read()`, `event()`, watchdog
  and `_supervise`; `last_event` goes. Unit tests in `unit/test_run_silence_unit.py` with a fake clock.
  Verify: `test_run_host.py` and the unit file pass, single-process; the size gate passes.
- [x] 1.3 `contributing/runners.md`'s notices line says silence counts only time troupe waits for the runner.
  Verify: read it; `scripts/check.py`'s docs checks pass.

## 2. Tests that count notices name them

- [x] 2.1 D4 in `test_flows_mid_step_ask.py` and `test_flows_mid_step_wait_for.py`: each exact unpack of
  `Run.Noticed`, and the log-kinds comparison of #860, says the codes and problems it got when it fails.
  Verify: both files pass, single-process; a deliberately wrong expectation shows the codes (checked by hand, not
  committed).

## 3. Integration

- [x] 3.1 The full check passes (slot): it passed on the fix commit (95a334e3).

## Workflow follow-up

- Windows CI passes the three tests on the PR, once it's marked ready.
- Archive by amending the last implementation commit once the review is clean.
- After the merge, check #914, #820 and #860 closed and their cards say Done.
