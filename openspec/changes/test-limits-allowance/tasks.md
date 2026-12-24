# Tasks

Each task's verify: the module passes; the stall the task names fails the old test and passes the new one (design D3).
A site whose stall never fails is noted here, with why, and in the PR body.

## 1. Before

- [ ] 1.1 Record the slowest-20 durations of every module this change touches, on main, under the slot (design D4).
  Verify: the list is saved for the PR body

## 2. `LIMITS` (design D1, D2)

- [ ] 2.1 `LIMITS` takes start, grace, run and silence from `WITHIN`, and `REAL_RUNNER_LIMITS`' grace is `WITHIN`;
  their docstrings say why. Verify: with the scripted runner exiting 3 s after `shutdown`, the tests #941 found
  failing on `LIMITS` (test_run_notices, test_perform_failed_audit) and a sample of plain `Harness` tests fail old and
  pass new
- [ ] 2.2 `test_flows_exits_integration.py`'s `SHORT` goes (its test takes `LIMITS`). Verify: the 3 s exit stall
  fails the old step-timeout test and passes the new one
- [ ] 2.3 `test_perform.py`'s outcome table's `base` is `LIMITS`. Verify: under the 3 s exit stall
- [ ] 2.4 `test_perform_failed_audit.py` is `replace(LIMITS, run_timeout=1.0)`. Verify: under the 3 s exit stall
- [ ] 2.5 `test_event_payloads_integration.py`'s `quick` is `replace(LIMITS, silence_announce=0.3)`. Verify: under the
  3 s exit stall
- [ ] 2.6 The coordinator's condition: list every test asserting on `run.silent` or counting events on a `Harness`
  without its own silence, and give any that needs a notice within 10 s its own (design D4). Verify: the list is here
  and in the PR body; those tests pass

## 3. The sweep's other sites (design D3)

- [ ] 3.1 `test_interim_integration.py` (start 10, grace 3, run 10)
- [ ] 3.2 `test_runner_conformance_integration.py`: `EXPIRING`'s 1 s grace, and the `10/10/30` limits of the real
  runner checks
- [ ] 3.3 The host tests' 10 s graces: `test_anthropic_host`, `test_openai_host`, `test_ollama_host`,
  `test_claude_code_host` (and its `took < grace`)
- [ ] 3.4 `test_claude_fixtures.py`'s 3 s grace
- [ ] 3.5 A last grep of the test tree (`RunLimits(`, `cancel_grace`, `start_timeout`, `GRACE`) for any site not listed
  here or in #941's table. Verify: each is fixed or listed with why

## 4. Finish

- [ ] 4.1 The slowest-20 durations after, compared with 1.1 in the PR body. Verify: no passing test grew
- [ ] 4.2 A flake hunt over the changed modules at `--load 2`, under the slot. Verify: no failure, reported in the PR
  body
