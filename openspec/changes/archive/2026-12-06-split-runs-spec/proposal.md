# Proposal: split-runs-spec, move a run's runtime and credential out of the runs spec

Issue: troupe-run/troupe#679, which arose from #647 / PR #676.

## Why

`openspec/specs/runs/spec.md` is 49,073 bytes, 79 under the size gate's limit of 49,152. The next change that adds a
requirement or a scenario to `runs` will fail the gate when it archives. An archive commit skips `check.py`, so that
failure would show up late. Moving one coherent group into a spec of its own now leaves `runs` room to grow.

## What Changes

- Four requirements move out of `runs`, word for word, into a new spec, `run-runtime`. Between them they say how a run
  uses its runtime and credential:
  - "Perform passes a runner only the variables it is known to need"
  - "A run's start records its runtime and where each value came from"
  - "troupe masks the credential in everything it keeps from a run"
  - "A rehearsal shows the run's runtime"
- `runs` drops by about 9.4 KB, to about 39.7 KB.
- Comments and docstrings that cite these requirements as `(spec: runs, ...)` cite `run-runtime` instead.
- No behaviour changes: no code path, schema, message or test assertion changes.

The issue also suggested a second group: following, noticing a stop without an end, and their settings. It's about
2 KB, so it would leave `runs` close to the gate again. The runtime and credential group frees more than four times
as much, and it's the more self-contained group: no other `runs` requirement depends on it.

## Capabilities

### New Capabilities

- `run-runtime`: how a run uses its runtime. What its start records of the runtime and where each value came from,
  what a rehearsal shows of it, the only environment variables and credential a runner is given, and masking the
  credential in everything troupe keeps from the run.

### Modified Capabilities

- `runs`: loses the four requirements above, which move to `run-runtime` unchanged.

## Impact

- **Specs:** `runs` (four requirements removed) and the new `run-runtime`. Neither open pull request touches `runs`:
  #686 (`step-references`) and #687 (`questions`) have no delta on it and cite none of the four requirements. The new
  spec's name isn't used anywhere else.
- **Code and tests:** citation comments only. `core/masking.py` and the tests that name these requirements:
  `test_masking.py`, `test_record_masking.py`, `test_perform_runtime.py`, `test_cli_config.py`,
  `test_perform_openai.py`, `test_perform.py`, `test_run_host.py`, `test_run_notices.py` and `test_event_schemas.py`.
  The same goes for the `runner-protocol` spec's cross-reference to masking.
- **Infrastructure:** a new spec needs its Purpose in troupe-run/infrastructure's `oob/troupe-spec-purposes.json`.
  That pull request follows this one.
