# Proposal

## Why

#671, from #669 (troupe#590, the config decider): the mutation report of run 47502837309 left 99 mutants surviving
on lines of the config handler that only integration tests reach. The mutation run uses the unit tests only
(contributing/quality-gates.md), so a line no unit test reaches reads as untested, and a later change could break it
with only the slow integration tests to notice. #669 answered the pure modules' survivors; this change answers the
rest.

## What Changes

- **Unit tests for the handler, `syncing._Run`** (design D1): each method driven directly with a fake store and fake
  files functions where the handler only wires values through (the sweep's, the files plan's, the write's and the
  marking's arguments, `_expect`, `_do`'s effects, a new run's starting state), and through `sync_config` over a
  theatre with no version control where the result shows it (an `after` effect's failure, a failed record's clean-up,
  config get's and a rehearsal's results). 91 survivors.
- **Unit tests for `projection.refuse` and `projection.still`** (design D2): the merged-file refusal's whole fix, and
  `still` refusing a planned write or finish whose file changed after the sweep. 6 survivors.
- **`deciding._work` drops the moves argument of `before_files`** (design D3): a hand move the sweep pairs always has
  its old files gone, so writing back from the old file's bytes never applies there. A test pins that invariant. 2
  survivors, removed with their code.
- **`# pragma: no mutate` on two lines** (design D4) where the only survivor turns `rehearse=False` into
  `rehearse=None`, which reads the same.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: no behaviour changes, the removed argument never took effect; `skip_specs: true`)

## Impact

- `packages/troupe/tests/unit/`: a new `test_config_syncing_handler_unit.py`, and tests added to
  `test_config_syncing_unit.py`, `test_config_files.py` and `test_config_sweep.py`.
- `packages/troupe/src/troupe/core/config/deciding.py`: one argument removed. `syncing.py`: two pragmas.
- No protocol, schema, error-code or spec change.
