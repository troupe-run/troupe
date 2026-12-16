# Proposal

## Why

#819: ruff 0.17.7 reports F402 ("Import `event` shadowed by loop variable") twice in
`packages/troupe-store-text/tests/integration/test_processes.py`, so every `check` leg of Dependabot's ruff 0.17.6 →
0.17.7 bump (#788) fails at lint. A loop variable named `event` hides the `event` helper the module imports from
`storetesting`. The issue named `packages/troupe/tests/test_processes.py`; on today's main the two errors are in the
store-text package's integration test, and they are the only errors ruff 0.17.7 finds in the repository.

## What Changes

- In the two tests that check the store's fallback poll (after a refused watch, and after a watch that never
  reports), the loop over the polled deliveries names its variable `polled_event` rather than `event` (design D1).
  The assertions are unchanged.
- The ruff pin stays as it is: #788 raises it.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none: a test-only rename with no behaviour change; `skip_specs: true`)

## Impact

- `packages/troupe-store-text/tests/integration/test_processes.py`: two loops' variable renamed.
- No source, protocol, schema, error-code, spec or dependency change. Once this merges, `@dependabot rebase` on #788
  should turn it green.
