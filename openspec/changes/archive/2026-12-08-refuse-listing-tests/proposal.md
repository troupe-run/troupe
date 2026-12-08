# Proposal

## Why

#712, from #671: a local mutation run of `projection.refuse` (unit tests only, as CI's run is) left 15 mutants
surviving on `refuse`'s branches that #671's list didn't cover. Every test refuses one file at a time and checks a
fragment of the message, so a refusal could join its files wrongly, lose its `path`, or change its problem text, and
no unit test would notice.

## What Changes

- Unit tests in `packages/troupe/tests/unit/test_config_files.py` that call `refuse` with two files for each of its
  three listing shapes (unknown files, files git merged from troupe's versions, other refused files) and assert the
  error's code, whole problem, whole fix, `path` and `details` (design D1).
- No runtime code changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The tests pin what `config-files` already requires of these refusals; no behaviour changes. The change sets
`skip_specs: true`.

## Impact

- One unit test file. No protocol, schema, error-code or spec change.
- Done when a local mutation run of `refuse` (`troupe.core.config.projection.x_refuse__mutmut_*`, unit tests only)
  leaves none of #712's 15 survivors.
