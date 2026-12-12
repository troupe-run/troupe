# Proposal

## Why

#760: run limits (#753, PR #755) merged with 255 mutants surviving on its changed lines (mutation run 48967640464).
The owner queued it as it was on 2026-12-12, with the tests to follow straight after. This change takes the 148
survivors in the modules that run things: `runners/host.py`, `runners/scratch.py`, `runs/perform.py`, `runs/plan.py`,
`runs/carry_on.py`, `runs/reentry.py`, `runs/recording.py` and `runners/outcome.py`. The pure modules
(`limit_settings`, `limit_layers`, `run_limits`, `run_limit_checks`, `policy`, `kind_checks`, `settings`) are the
other half, on branch `run-limits-unit-tests`. Until each survivor is answered, a later change could undo how a run's
limits reach its runner, its record and its messages, with only the slow integration tests, or nothing, to notice.

## What Changes

- **Unit tests** for each survivor a test in the test process can reach (design D1 to D5): scratch's refusal, notice
  and path checks; the transcript and timeout fixes outcome gives; reentry's refusal of a run with no recorded
  limits; `prepare`, `_ready` and `perform` holding perform's `--timeout`, through the files theatre resume's unit
  tests use; the config layers `plan` gives a flow's step; `remaining` carrying a performance's `--timeout` on; the
  recorder's limits and the performance's recorded timeout; and the limits a run that couldn't start reports.
- **`# pragma: no mutate`** on each line only a runner process reaches (design D6: host's `_supervised` and the
  callbacks `_run_actor` hands its run), with its reason naming the integration test that fails when the line is
  changed, checked by applying each mutant by hand and running that test.
- **Equivalent mutants** get a pragma saying why no behaviour differs (design D7).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: tests and mutation pragmas only, no behaviour change; `skip_specs: true`)

## Impact

- `packages/troupe/tests/unit/`: new unit test files for the modules above (design D1 to D5).
- `packages/troupe/tests/integration/test_run_host.py` and `tests/fake_runner.py`: two integration tests, and a
  fake runner mode for one of them (design D6).
- `packages/troupe/src/troupe/core/runners/host.py`: pragmas and their reasons, `_Run(...)`'s arguments one per
  line, and two message literals split in two, their values unchanged.
- No behaviour, protocol, schema, error-code or spec change. A survivor that turns out to be a real bug is raised
  with the owner before anything is fixed.
- Closes #762, this half's sub-issue of #760.
