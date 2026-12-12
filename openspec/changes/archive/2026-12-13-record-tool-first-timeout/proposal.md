# Proposal

## Why

#761: `troupe perform <flow> --timeout <duration>` doesn't record the timeout when the flow's first step is a tool
(`wait`, `ask`, `wait-for`). The tool's run records the performance's start in `runs/tool_runs.py`, which builds
`Performance(...)` without `timeout=`. An actor's first step records it through the recorder, which passes it. Once
the flow pauses, `resume` and `approve` carry it on through `carry_on.remaining`, which takes the flag from
`Performance.Started`'s `timeout`. So every actor step after the pause runs under the next layer, not `--timeout`.
That breaks the run-limits requirement that `--timeout` sets the run timeout of every actor run the performance
starts. It surfaced while answering #760's mutation survivors (#762, PR #765).

## What Changes

- A tool's first step records the performance's `--timeout` in `Performance.Started`, as an actor's first step
  does.
- A unit test: a flow whose first step is a `wait`, performed with `--timeout`, records it, and the actor step
  carried on after the wait is readied with it, source `flag`.
- The run-limits spec gains a scenario for a flow whose first step is a tool.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `run-limits`: "Perform's timeout is a parameter of the command" gains a scenario saying `--timeout` holds for an
  actor step carried on after a first tool step's pause.

## Impact

- `packages/troupe/src/troupe/core/runs/tool_runs.py`: one argument.
- `packages/troupe/tests/unit/`: a new test file.
- `openspec/specs/run-limits/spec.md`: one scenario. No protocol, schema or error-code change.
- A performance recorded before this fix, with a tool first and `--timeout`, carries on without it: pre-1.0, no old
  records are read.
