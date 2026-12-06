# Proposal: step references, flow inputs, and reading back every earlier step

Issue: troupe-run/troupe#649, slice 4 of 0.6.0 ("Cues", under #640). It builds on #647's tool steps
(`pause-and-resume`, archived) and uses #646's typed values (`value-types`). The rules were decided by the owner on
2026-12-05, in [#641 Q11 Part 2](https://github.com/troupe-run/troupe/issues/641#issuecomment-7432246439),
recorded on #640 ([comment](https://github.com/troupe-run/troupe/issues/640#issuecomment-7432246824)).

## Why

A flow today is fixed when it's written: a `wait-for` step can only name the PR written into its config, and no step
can use what an earlier step found. The owner reversed #640 Q3's "steps can't refer to each other's output by name":
a flow takes typed inputs when it's performed, a step can take a whole value from those inputs or from an earlier
step's output, and every step can read back every earlier step, whatever kind it was. This slice builds that, so
`wait-for` (a later slice) can wait on the PR a performance was given.

## What Changes

- **Step ids.** A flow's step, an actor's or a tool's, MAY have an `id:`, following the actor name rule and unique in
  its flow. Two steps with one id are refused, naming both.
- **Flow inputs.** A flow MAY declare `inputs`, a map from a name to one of #646's type declarations
  (`inputs: {pr: {type: number}}`). Each declared input is required. A malformed declaration is refused when the
  flow is set or swept, naming the input and the declaration's field.
- **`troupe perform <flow> --input name=value`**, repeatable. Each value is parsed by its input's type when the
  perform starts. A missing input, one the flow doesn't declare, one given twice, and a malformed value are refused
  before anything is recorded, naming the input and its type. `--input` for an actor is refused: only a flow has
  inputs. A rehearsal checks them the same way.
- **The inputs are recorded** with the performance's start, as typed values, so a resumed performance carries on
  with exactly what it was given.
- **References in a tool step's `with`.** A value in `with` is either written as today, or a reference:
  `{input: name}` or `{step: id, output: name}`. A reference takes a whole value; there are no string templates.
  Any other object is refused.
- **References are checked when the flow is set or swept:** the input or step exists, the step comes earlier, the
  step is a tool step whose tool declares that output, and the types fit (the same type; for a choice, every label
  the source can give is one the input takes, and a `several` source only into a `several` input). Otherwise the
  flow is refused, naming the step, the reference and the rule. A reference to an actor step is refused: an actor
  step has no typed outputs until #640's `agent-step-tools` slice.
- **A reference is resolved when its step starts**, from the performance's recorded inputs or the earlier run's
  recorded output, and the resolved value is checked against the tool input's own declaration (its bounds). A
  reference to an input is checked at the perform's start too, so a value outside a tool's bounds is refused before
  anything runs. A step output outside the bounds ends that step's run `could-not-start`, naming the reference and the
  bound, and the flow stops as it does for any step that doesn't succeed. The run's start records the resolved
  values, as it records any tool input.
- **Read-back of every earlier step**, extending #124 3c. Each earlier step's history folder,
  `.troupe/performance/<n>-<actor or tool>/`, also holds `step.json`: its step number, its id when it has one, its
  kind (`actor` or `tool`), its actor or tool, its inputs and outputs (typed, as recorded) and its status (its run's
  outcome and, for an actor step, its changes' state), for actor and tool steps alike. An actor step's inputs and
  outputs are empty until `agent-step-tools`. When the performance has inputs, `.troupe/performance/inputs.json`
  holds them, typed, from the first step on, and a step's direction names them. The files stay read-only and are
  never part of any diff. A tool step reads earlier steps by reference.
- **A tool step's output is still its brief** (#640 Q3), with references added on top.
- **BREAKING** (protocol, pre-1.0 rule in `contributing/releasing.md`): the flow config schema's step gains `id` and
  its `with` takes references; the flow gains `inputs`; `Performance.Started` gains `inputs` (required, `{}` when
  there are none); the `perform` request gains `inputs`; a tool step's rehearsal names its step-output references;
  a new schema for `step.json`; new error codes for a refused input and a refused reference.
- **Docs:** build-a-flow (inputs, ids, references and read-back), the config schema reference and the CLI reference
  (`--input`).

## Capabilities

### New Capabilities

- `step-references`: a flow's typed inputs and how `perform` takes them, step ids, references in a tool step's
  `with`, how they're checked when a flow is set or swept, and how they're resolved and checked when their step
  starts.

### Modified Capabilities

- `flows`: earlier steps' history holds `step.json` for every kind of step, each step's worktree holds the
  performance's inputs, and a step's direction names them.
- `tools`: a tool step's `with` value is written as before or is a reference.
- `performances`: a performance's start records its inputs.
- `cli`: `troupe perform` takes `--input name=value`.
- `client-protocol`: the `perform` request carries inputs.

## Impact

- `protocol/`: `config/flow.schema.json` (step `id`, `with` references, `inputs`), `events/performance-started`
  (`inputs`), `client/perform-request` (`inputs`), error codes. The protocol's next release is a minor bump.
- `packages/troupe`: config's flow checks (`core/config/kinds.py`, `core/config/tool_steps.py`, regenerated
  `core/config/models.py`); flow planning (`core/runs/plan.py`) and perform's driver (`core/runs/perform.py`)
  for parsing inputs and resolving references; resume (`core/runs/resume.py`) resolving references from the
  record; the history files and direction (`core/runs/briefs.py`); the CLI's perform (`cli/table.py`,
  `cli/commands.py`).
- A new spec, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json` gains `step-references`' Purpose in a
  pull request merged after this one.
- Out of scope: how an agent declares and sets its own outputs, and the `Steps` tool for agents (both #640's
  `agent-step-tools`); references in an actor step; string templates; optional inputs or defaults; `wait-until`,
  `ask` and `wait-for` themselves.
