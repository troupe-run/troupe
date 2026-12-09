# Design

## Context

See proposal.md for why. `inputs.parse` takes the flow's declarations as `troupe_plugin_sdk.values` objects and the
inputs as the CLI sends them (a string, or a list of strings), and parses each with `values.parse` in a
`values.Recording`. `machine_recording` reads the session's clock and zone provider. `rehearsals.rehearsed` takes a
prepared perform, what's performed, the readied steps, the direction, the worktree base and the parsed inputs, and
builds an `m.Rehearsal`. Neither module starts a process or touches a store.

## Goals / Non-Goals

**Goals:**

- Every branch of both modules runs in a unit test, in-process, through the module's own functions.
- A test fails when what an input refusal says or carries changes, when parsed inputs change, or when what a
  rehearsal shows changes.

**Non-Goals:**

- Testing `values` parsing itself or `direction_for`: their own tests do. The tests use them as they are, to check
  what these modules pass them and do with their result.
- Testing perform's own preparation: the integration suite does.

## Decisions

### D1. Real declarations and values, no stand-in for `values`

`parse` is driven with real `values.Text`, `values.Number`, `values.Choice` (several and not) declarations, so a
test checks the refusal `values.parse` gives, as this module words it. Alternative considered: a stand-in
`values.parse`, which would leave the `refusal.problem`/`refusal.valid` wording untested.

### D2. Exact errors, not "raises"

Each refusal test asserts the error's code, `problem`, `fix` and `details` in full, so a mutant in any string or key
fails a test. Where the order of checks matters (undeclared before missing; the first name in sorted order), a test
gives two faulty inputs and asserts which one is named.

### D3. Rehearsals: real plans, a minimal stand-in for `_Prepared`

`_StepPlan`, `_What`, `_ToolStepPlan`, `StepPosition` and `_Ready` are built directly (frozen dataclasses), so the
`isinstance` checks and `_rehearsed_approvers` run for real. `_Prepared` holds a session, a store and backends that
a rehearsal never reads; the tests pass a stand-in with only `admission` (an object with `to_data()`), which is all
`_rehearsal` reads. The expected direction is computed independently in the test (the flow's direction, then
"The performance's inputs:" lines, then the step's own) and checked through its sha256 and length.

### D4. One file per module, one commit each

Order: inputs (#715), then rehearsals (#716). New files `test_runs_inputs_unit.py` and
`test_runs_rehearsals_unit.py`.

### D5. Measured locally, one module at a time

With the local mutation slot granted each time: mutmut in a throwaway clone with this branch's tests, the unit
tests only, scoped to one module, at most 2 children, `scripts/mutation.json`'s settings, with the clone's copy
setting `mutant_memory_mb` to null (macOS refuses `RLIMIT_AS`, which would count every mutant caught). The
repository's copy is unchanged.

## Risks / Trade-offs

- The `_Prepared` stand-in could drift from the real class → it carries only the one attribute `_rehearsal` reads;
  if `_rehearsal` reads another, the test fails with an `AttributeError`, not a false pass.
- CI's mutation-pr mutates only changed source files, so for a tests-only PR the local scores are recorded in the PR
  body, and the next nightly run confirms them.
