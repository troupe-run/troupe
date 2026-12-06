# Design: step references, flow inputs, and reading back every earlier step

See proposal.md for why. The requirements are in `specs/step-references` (new) and the deltas to `flows`, `tools`,
`performances` and `client-protocol`. `troupe perform`'s `--input` is stated in `step-references` ("Perform takes a
flow's inputs by name") rather than as a delta to `cli`, whose spec was already at the size limit.

## Context

- A flow is `flows.<name>` with `steps` (`core/config/kinds.py` `flow_problems`); a tool step's `with` is checked
  against its tool's declaration in `core/config/tool_steps.py`, parsing each value with the SDK's `values.parse`.
  `with` values are `str | number` (`config/flow.schema.json`, generated into `core/config/models.py`).
- Config objects are groups and every other value is whole (spec: config). A step list is one whole value, so a
  reference object inside a step is fine; `inputs` is a map of groups, each a type declaration.
- `core/runs/plan.py` turns a flow into step plans when perform prepares, parsing each tool step's inputs to typed
  values up front (`tools.inputs`). `core/runs/perform.py` records `Run.Started` with `tool: {name, inputs}` typed;
  `Run.Ended` records a tool's typed `output`. Resume (`core/runs/resume.py`) re-plans from config at the
  performance's start version.
- `core/runs/briefs.py` builds each step's direction and the history files under `.troupe/performance/`
  (`HISTORY`), from `Earlier` values built in `perform._earlier` from each run's events.
- The SDK (`troupe_plugin_sdk.values`) reads declarations, parses a given value (`parse`), checks a typed value
  against a declaration (`check`) and reads recorded values (`read_value`).

## Goals / Non-Goals

**Goals:** the whole of #649's scope; references and inputs decided in one named module each, reused by config's
checks, perform, resume and the rehearsal; everything resolved from the record, so a resume never re-reads anything
the start didn't record.

**Non-Goals:** declared outputs for actors and the agents' `Steps` tool (#640 `agent-step-tools`); references in an
actor step; optional inputs or defaults; showing inputs in `troupe status` (they're in `troupe logs`, with the
performance's start).

## Decisions

### D1. The flow schema: `inputs`, `id` and a reference form in `with`

`config/flow.schema.json` gains:
- `inputs`: an object whose keys follow the actor name pattern and whose values are
  `../value.schema.json#/$defs/declaration` (the same `$ref` the tool declaration schema uses).
- `id` on both step forms, with the actor name pattern.
- `with`'s values become `oneOf`: a string, a number, `$defs/inputReference` (`{input}` only, required, strict) or
  `$defs/stepReference` (`{step, output}` only, both required, strict).

Models are regenerated (`uv run scripts/generate_models.py`). A declaration is a group in config's terms, so
`troupe config set flows.release.inputs.pr.type=number` works leaf by leaf, as an actor's options do; a choice's
`options` is a list, so one whole value.

*Alternative:* a flat `inputs: {pr: number}` shorthand. Rejected: it would be a second way to write a declaration,
and bounds and choices need the full form anyway.

### D2. One module decides references: `core/config/references.py`

It holds the reference forms (`is_reference(value)`, a small `Reference` union of `InputRef` and `StepRef`), the
config check (`reference_problems(base, flow)`), and resolution (`resolve(...)`, D6). `flow_problems` calls the check
after the schema and tool checks pass; `tool_step_problems` treats a reference as given and skips parsing it (spec:
step-references, "A reference counts as a given input"). Step-id rules (unique, name rule) sit in the same module,
since references are their only consumer.

Problems are `kinds.Problem`s on `(flows, <name>, steps)` or `(flows, <name>, inputs, <input>)`, worded as the other
flow problems are, naming the step as `step <n> (<actor or tool>)`, and never repeating a value that isn't a name
(spec: config, "A refused config value is repeated nowhere"). A refused input declaration repeats the SDK's
`DeclarationRefused.problem` and `valid`, not the value.

### D3. When types fit

A reference fits when the source's declaration (the flow input's, or the earlier tool's output field's) and the
target's (the tool input field's) name the same type. For `choice`, also: every source label is a target label, and
a source with `several: true` fills only a target with `several: true`. A single-label choice into a several-target
is allowed (one label is a valid several value).

Bounds, precision, units and zones aren't compared when the flow is set: a today-relative bound has no fixed value,
and a source with no bounds would refuse every bounded target. Instead the resolved value is checked exactly with
`values.check` against the target's declaration (D6), as the spec says.

*Alternative:* require the source's bounds to sit inside the target's. Rejected: undecidable for today-relative
bounds and too strict for an unbounded input, which is the common case.

### D4. `--input` on the CLI, parsed in core

The CLI collects `--input name=value` (repeatable, `action="append"`) and splits each at the first `=`; a value with
no `=` is a usage error naming the flag's form. It sends `inputs` in the `perform` request as given: a string, or a
list of strings when a name is repeated. Core decides everything else (the CLI is a thin client): in `plan.py`,
`flow_inputs(declared, given, recording)` refuses an actor with inputs, an undeclared name, a missing input, a
repeated name whose declaration isn't a choice of several, and a value `values.parse` refuses. The refusal is
`performance.input-refused`, details `{input, type, problem, valid}`, never the value. The recording is the machine's
clock and zone (value-types D4), the same one a datetime input is read in: the zone comes from the session's zone
provider (`troupe.core.zones.machine_zone`, wait-until D8), asked only when the flow declares inputs.

### D5. Inputs are recorded with the performance's start

`Performance.Started` gains `inputs`: required, a map from name to a typed value (`value.schema.json`), `{}` for an
actor or a flow with none. It's the only place inputs live: resume reads them back with `values.read_value`, and
`inputs.json` is written from them. The perform-request schema gains optional `inputs` (strings or lists of
strings); absent means none.

### D6. A reference is resolved, and checked, when its step starts

A tool step's plan keeps its `with` unresolved: values written in place are parsed when the plan is made, as today;
references stay references. When the step's run is about to start, `references.resolve` takes the performance's
recorded inputs and the outputs recorded by the performance's earlier runs (by step id, read from the flow at the
start's config version), returns typed values, and `values.check` checks each against the tool input's
declaration.

- **Input references** are also resolved and checked when perform prepares, for every step, so a perform whose input
  breaks a tool's bounds is refused before anything is recorded (`performance.input-refused`, naming the input, the
  step and the bound).
- **Step-output references** can only be checked at the step's start. When one is refused, the run's start is
  recorded with the resolved inputs (each a valid value of its type, so the record is true), and its end with
  outcome `could-not-start` and the error `run.reference-refused`, details `{step, input, reference, problem,
  valid}`. The flow then stops as for any step that doesn't succeed. `could-not-start` over `failed`: the tool never
  ran, which is what that outcome already means for an actor whose runner never started.
- Resume uses the same function, reading the same records, so a resumed performance resolves exactly what an
  uninterrupted one would.

### D7. The rehearsal shows step-output references unresolved

A rehearsal resolves input references (the inputs are given) and shows step-output references as what they name.
A tool step's rehearsal gains `references`, beside its `tool`: a map from input name to `{step, output}` for inputs
that are resolved only when the step runs, present only when there's at least one. The tool's `inputs` holds the
rest, typed. It sits beside `tool` rather than in it, because `tool` is Run.Started's tool data, whose inputs are
always resolved. The CLI shows them as `for: from step first's for`.

### D8. Read-back: `step.json` and `inputs.json`

`briefs.history_files` writes, for each earlier step, `step.json`:

```json
{"step": 2, "id": "pause", "kind": "tool", "name": "wait",
 "inputs": {"for": {"type": "duration", "value": 0}},
 "outputs": {"for": {...}, "due": {...}, "resumed": {...}, "early": {...}},
 "status": {"outcome": "succeeded"}}
```

`id` is present only when the step has one. An actor step has `"kind": "actor"`, `"inputs": {}`, `"outputs": {}`
and `"status": {"outcome": ..., "changes": <its changes' state>}`. Values are the typed forms as recorded, so a
reader parses them with the SDK's `read_value`. A new schema, `protocol/schemas/performance/step.schema.json`,
defines the file, strict, and a test validates every written file against it, so the shape agents read is a
published contract `agent-step-tools` can reuse. `output.json` stays, unchanged (spec: tools).

When the performance has inputs, `.troupe/performance/inputs.json` holds them as recorded (a map of typed values),
in every step's worktree from the first. It's written by the same seam that writes the history today, so it is
read-only to tools and outside every diff (`.troupe/` is left out of diffs).

`Earlier` gains the step's id, its kind and its recorded inputs, outputs and status, filled in `perform._earlier`
from the run view.

### D9. The direction names the inputs

`direction_for` takes the performance's inputs and, when there are any, adds a block after the performance's
direction: `The performance's inputs:` then `<name>: <value_text(value)>` per input, in name order: config holds
a flow's inputs as a group, and a group's members are kept sorted, so name order is the order the flow file shows
them in.

## Risks / Trade-offs

- [No tool today has a bounded input, so D6's bound checks can't be shown with `wait`] → tests register a test-only
  tool declaration with a bounded duration (through the tools registry's declaration reader, the shape a plugin's
  tool will use), and name what they check.
- [A step-output reference refused at run time stops a flow mid-way] → it's the only sound answer when values come
  from runs; inputs, which are known up front, are refused before anything is recorded.
- [`step.json` duplicates `output.json` for tool steps] → kept: `output.json` is in the spec and readers already use
  it; `step.json` is the one shape for every kind.
- [Renaming a flow input or a step id breaks references] → the flow check runs on every change and sweep, so a
  rename that leaves a dangling reference is refused, naming it.

## Migration Plan

Pre-1.0, no old records to read (project rule): `inputs` is required in `Performance.Started` from this change. The
protocol's next release is a minor bump, noted in `protocol/CHANGELOG.md`. After this PR merges, an infrastructure
PR adds `step-references`' Purpose to `oob/troupe-spec-purposes.json`.
