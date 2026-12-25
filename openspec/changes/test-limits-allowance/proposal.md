# Proposal

## Why

`packages/troupe/tests/runtesting.py`'s `LIMITS` is the run limits every in-process `Harness` run gets unless a test
says otherwise: a 10 s start, a 2 s cancel grace, a 20 s run and a 10 s silence. After `shutdown` the scripted runner
must exit within 2 s or it's killed, and the run ends failed with `run.unclean-exit`. That's #662's kind of bound, a
step the test doesn't control held to what only an idle machine meets, and hundreds of runs take it. The same
hand-written numbers sit in `test_flows_exits_integration.py`'s `SHORT` and a handful of other tests.
load-bound-flakes-sweep (troupe#941) fixed the rest of the class with the shared `TROUPE_TEST_ALLOWANCE`, but left
these two files while #910 and #931 changed them (troupe#935). Both have merged.

## What Changes

- **`LIMITS` takes all four limits from the allowance** (coordinator decision, 2026-12-25, option A): start
  `WITHIN`, cancel grace `WITHIN`, run `2 × WITHIN`, silence `WITHIN`, as #941's `SHORT` and `QUICK_SILENCE` do.
  `REAL_RUNNER_LIMITS`' grace becomes `WITHIN` too.
- **Each other site that hand-writes the same limits becomes `replace(LIMITS, <its subject>)`** and keeps only the
  bound it tests: `test_flows_exits_integration.py`'s `SHORT` (the step's own `1s` timeout is the subject),
  `test_perform.py`'s outcome table, `test_perform_failed_audit.py` (run timeout 1 s),
  `test_event_payloads_integration.py`'s `quick` (silence 0.3 s; #941 dropped it on a pointer naming the wrong file).
- **A sweep of the test tree for the rest of the kind**: every other fixed run limit on a step a test doesn't control
  that #941 left out (the runner hosts' 10 s graces, `test_claude_fixtures`' 3 s, `test_interim_integration`, the
  conformance tests' `EXPIRING` and their `10/10/30` limits, `perform_child`, which inherits `LIMITS`). Each is planted
  with the stall load causes. One that fails is fixed the same way; one that never fails is listed, with why.
- **The same kind outside run limits**, which neither #888 nor #941 lists (coordinator decision, 2026-12-25, scope
  option A): claude-code's process-stop `MARGIN`, openai's fake-endpoint `CLOSE_SEEN_WITHIN` and
  `GATE_PASSED_WITHIN`, and in scripts' tests stop_tree's `GONE_WITHIN`, quiet_servers' `READ_WITHIN`, flake_hunt's
  `gone_within`, `LOAD_GONE_WITHIN`, `STOP_MARGIN` and hung-rounds slack, and flake_campaign's `STOP_MARGIN`. Each
  takes its suite's own allowance reader. The two that need a choice first, ollama's `AFTER_DEADLINE` and stop_tree's
  `EACH_WITHIN`, are troupe#945.
- Any test that asserts on `run.silent`, or counts events, and relied on `LIMITS`' 10 s silence without setting it,
  sets its own; they're listed in the PR (coordinator condition).
- A passing run's time doesn't grow: the slowest-20 durations of the changed modules before and after are compared in
  the PR (coordinator condition).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. Tests only: no product code, setting, default or spec changes (`skip_specs`).

## Impact

`packages/troupe/tests`: `runtesting.py`, `perform_child.py` (by inheritance) and the integration modules named
above; one test module each in `plugins/runner-claude-code` and `plugins/runner-openai`; four in `scripts/tests`.
troupe#938's files aren't touched.
