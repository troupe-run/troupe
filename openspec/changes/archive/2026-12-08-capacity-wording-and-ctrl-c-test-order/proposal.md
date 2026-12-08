# Proposal

## Why

Two tests no longer say exactly what they check, and one of them depends on test order.

- troupe-run/troupe#722: `scripts/tests/unit/test_capacity_legs.py`'s merge-group lost-leg test accepts two re-queue
  wordings (#721), so troupe's `main` stayed green while troupe-run/infrastructure#539's `scripts/runner_capacity.py`
  was delivered. That delivery is now on `main` (597c9e48), so the pre-#539 line is never printed. Keeping it lets a
  regression back to it pass.
- troupe-run/troupe#723: `packages/troupe/tests/integration/test_cli_runs.py`'s
  `test_each_ctrl_c_during_perform_announces_cancelling_and_counts_the_presses` fails when it runs without an earlier
  test having imported `troupe.cli.config`. It patches `commands._call` with a perform stand-in and then calls
  `configure(...)`, whose `troupe config set` imports `troupe.cli.config` lazily (`table._run_set`, design D2 of that
  change). On a first import `config` binds the stand-in through `from troupe.cli.commands import _call`, so
  `config set` gets the perform result and fails with `KeyError: 'notices'`. Run in its file it passes, so the
  outcome depends on order and on how xdist splits tests.

## What Changes

- `scripts/tests/unit/test_capacity_legs.py`: the merge-group lost-leg test asserts the one line #539 delivers,
  exactly. Its name drops "in either wording", and the transition comment goes.
- `packages/troupe/tests/integration/test_cli_runs.py`: the Ctrl-C perform test configures the actor before it patches
  `commands._call`, so the stand-in reaches only `perform`. A comment says why the order matters.
- No runtime code changes. `scripts/runner_capacity.py` is delivered from troupe-run/infrastructure and isn't touched.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The `quality-check` scenario "A leg never gets a runner in the merge queue" is unchanged (the delivered line
meets it), and the Ctrl-C test checks the same `runs` behaviour as before. The change sets `skip_specs: true`.

## Impact

- Two test files. No runtime code, no spec, no delivered file.
- Closes troupe-run/troupe#722 and troupe-run/troupe#723.
