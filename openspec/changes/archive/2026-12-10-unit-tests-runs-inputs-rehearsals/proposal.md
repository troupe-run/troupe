# Proposal

## Why

The nightly mutation run (troupe-run/infrastructure run 48084289988) scored `troupe.core.runs.inputs` 0% (#715, 162
mutants) and `troupe.core.runs.rehearsals` 0% (#716, 122 mutants), every mutant reached by no test in the test
process. Both are tested end to end through `troupe perform`, which runs the client in a subprocess that mutmut
can't see, so nothing in-process checks how a performance's inputs are parsed and refused, or what a rehearsal
shows.

## What Changes

- New unit tests under `packages/troupe/tests/unit`, one module at a time, that run each module in-process and
  reach no process, socket or git theatre (the kinds detector checks every one):
  - `troupe.core.runs.inputs`: `parse` over real `values` declarations: inputs in declared order as typed values;
    each refusal (`performance.input-refused`) for an input that's undeclared, missing, given more than once when
    it isn't a choice of several, or of a value its type refuses, with its problem, fix and details (`flow`,
    `input`, `problem`, `valid`, `type`), the first refused in name order, and a name that isn't one never shown;
    a choice of several taking a list; `refuse_for_actor`; `refused` with and without `type`/`step`;
    `machine_recording` from a stand-in session's clock and zone; `read` and `data` round-tripping.
  - `troupe.core.runs.rehearsals`: `rehearsed` over real plan objects (`Performed`, `_StepPlan`, `_ToolStepPlan`,
    `_Ready`) and a stand-in `_Prepared` carrying only what a rehearsal reads: an actor's one run, a flow's first
    step with every step beside it, each actor step's direction (the flow's, its inputs and its own, as
    `direction_for` builds it) summarised by hash and length, a tool step's inputs with an input reference
    resolved and a step-output reference shown as what it names, the worktree base only for a worktree step,
    the runtime and approvers, and an actor performance whose step is a tool's refused.
- No source change: the tests pin what the code does today. A defect a test finds is raised as its own issue.
- Not `troupe.core.runs.resume` (#694): troupe#724 changes it, so its tests follow once that merges.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. Only tests change; no behaviour does (`skip_specs: true`).

## Impact

New unit test files under `packages/troupe/tests/unit/`, each under the size gate's warning. The two modules'
mutation scores rise over 60%, measured locally with mutmut on the unit tests only, one module at a time, and judged
by the nightly run. Closes #715 and #716.
