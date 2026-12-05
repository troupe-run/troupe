# Proposal

## Why

#662: in the merge queue for #645 (run 47481247128, Windows, Python 3.15),
`test_run_host.py::test_a_cancelled_run_keeps_no_error_and_its_audit_names_the_change` found an empty audit where it
expected `src/a.py`. The race is in the test, not the product.

The scripted runner plays steps back to back. It reads troupe's messages only where a step waits, so it can't see
`run/cancel` until it reaches the script's `hang`, after the `writeFile`. The host's watchdog starts once `run/start`
is answered. If the cancel is already set by then (it's set 0.5 s after the test starts, and starting a Python runner
on a loaded Windows machine can take longer), the watchdog sends `run/cancel` at once. Then, after `cancel_grace`, it
kills the runner. The test harness's `FAST` limits set that grace to 2.0 s. A runner that stalls for more than 2 s
between answering `run/start` and writing the file is killed before it writes. Then the audit is right to find no
change, and the test fails.

This was reproduced on macOS: the same test, with the runner stalled 2.5 s inside `Path.write_bytes`, returned
`cancelled` with an empty audit, as on CI. The product behaves correctly: a runner killed before it changes anything
has changed nothing, and the audit says so. The effects spec's scenario says the run changes a file "and is then
cancelled". The test didn't make sure of that "then".

The same race reaches every `FAST` test that relies on the steps before a `hang` having taken effect when it cancels
or times out the run. That includes the timed-out audit test, the cancelled-transcript test (its records are sent
before the runner reads the cancel) and the cancelled-by-caller test (it asserts the runner exited, not killed).

## What Changes

- **The harness's `FAST` limits give a cancelled runner 30 s, not 2 s, to stop** (design D1). The scripted runner
  honours `run/cancel` and `shutdown` as soon as it reads them, so a long grace costs a passing test nothing. It only
  stops a stall on a loaded runner from becoming a kill that cuts earlier steps short. Tests that check the kill
  after the grace already set their own `cancel_grace`, and keep it.
- **A regression test with a stalled runner** (design D2): the cancelled-run and timed-out-run audit tests also run
  against the scripted runner with a 3.5 s stall before each file write. With the old 2.0 s grace, both find an
  empty audit. With the fix, both name the change.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: the product's behaviour is unchanged and already matches the effects spec; `skip_specs: true`)

## Impact

- `packages/troupe/tests/run_host_shared.py` (`FAST`) and `packages/troupe/tests/integration/test_run_host.py`.
- No product code, protocol, schema, error-code or spec change.
