# Tasks: silence-counts-only-the-runner

## 1. The run host's silence clock

- [ ] 1.1 Tests first, in `integration/test_run_host.py`, each failing on main: an audit whose `before()` takes past
  the threshold, with a prompt runner, raises no `run.silent`; an `on_event` that takes past the threshold, with a
  prompt runner, raises none. The existing `test_a_quiet_runner_is_announced_as_silent` passes unchanged, and a
  runner sending only transcript records past the threshold is announced (D2).
  Verify: run alone, single-process; the two new ones fail before 1.2 and pass after.
- [ ] 1.2 `host.py` (D1, D3): `waited` and `waiting_since` in `_Run`, kept by `read()` in a `finally`, cleared by an
  event; the watchdog measures with them. `last_event` goes.
  Verify: `test_run_host.py` passes, single-process; mutmut-relevant lines have a test that fails for each.
- [ ] 1.3 `contributing/runners.md`'s notices line says silence counts only time troupe waits for the runner.
  Verify: read it; `scripts/check.py`'s docs checks pass.

## 2. Tests that count notices name them

- [ ] 2.1 D4 in `test_flows_mid_step_ask.py` and `test_flows_mid_step_wait_for.py`: each exact unpack of
  `Run.Noticed`, and the log-kinds comparison of #860, says the codes and problems it got when it fails.
  Verify: both files pass, single-process; a deliberately wrong expectation shows the codes (checked by hand, not
  committed).

## 3. Integration

- [ ] 3.1 The full check passes (slot), and Windows CI passes the three tests on the PR.

## Workflow follow-up

- Archive by amending the last implementation commit once the review is clean.
- After the merge, check #914, #820 and #860 closed and their cards say Done.
