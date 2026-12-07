# Proposal

## Why

#649 let a flow's tool steps reference earlier steps' typed outputs, but an actor's step has none: an agent can't
hand a later step a value such as the PR it opened, and can only find what earlier steps produced by reading files.
#650 (slice 5 of 0.6.0, "Cues", under #640; approved by the owner on 2026-12-05) gives agents two troupe tools:
`Steps`, to read every earlier step's typed inputs, outputs and status by name, and `Output`, to set the outputs its
actor declares, checked as it sets them, so later steps can reference them. It partly reverses #124 decision 3c (a
troupe tool "such as `Steps`" was rejected because the read-only files reach the history): the files stay, and
typed values are found by name and type more reliably than by reading files (the owner's principle on #641).

## What Changes

- **Outputs declared on the actor**: `outputs: {pr: {type: number}, summary: {type: text, required: false}}`, each
  with one of the value types (#646). An output is required unless it says `required: false`.
- **`Steps`**, offered to every agent in a performance whatever its actor declares, and needing no effect.
  `Steps()` lists every earlier step (its id or `#n`, its kind, its actor's or tool's name, its status, and its
  inputs and outputs, each with its name, type and value); `Steps(step: "<id>")` gives one step in full. Large
  values are cut by named limits, saying where the whole value is. In a one-step performance it returns an empty
  list. Earlier steps' events and diffs stay files, as #124 3c decided.
- **`Output(name, value)`**, offered when the actor declares outputs. It's checked against the output's type at
  the call: a value its type refuses is an error result naming the type, and the agent can retry. The last value
  set wins.
- **Checked at the run's end, like `expect`.** Outputs travel in the runner's result event. A missing required
  output, or one the declaration refuses, fails the run, naming it ("writer didn't set output pr"). A succeeded
  actor run records its outputs with its end. They appear in the next step's brief, in the step's `step.json`, and
  in its `output.json`, the same file a tool's step has (the owner's choice through the orchestrator, 2026-12-07,
  over #650's "outputs.json").
- **References to an actor's output**, `{step: write, output: pr}`, are checked when the flow is set or swept: the
  step's actor must declare the output, with a type the input takes. This replaces #649's "an actor's step has no
  outputs to name yet".
- **How runners offer them.** troupe's own runners (Anthropic, OpenAI, Ollama, mistral.rs) get both tools through the
  SDK's tools. Claude Code gets them through the troupe MCP server its runner already has, which now starts whenever
  `Steps` or `Output` is offered, not only for `Delete` or `Move`. The scripted runner supplies outputs from its
  script. A runner that can't offer the tools fails a perform (and `perform --rehearse`) of an actor with outputs,
  naming the runner; without outputs, such a runner just doesn't offer `Steps`.
- **A runner contract change**, released as a protocol change: the `step-tools` capability, run start's `outputs`
  (the declarations), the result event's `outputs` (the values), and the two tools' published definitions.

Out of scope: pausing tools mid-step (`wait`, `ask`, `wait-for`), which come with #640's runner-resume slice.

## Capabilities

### New Capabilities

- `step-tools`: an agent's `Steps` and `Output` tools, an actor's declared outputs, and how they're checked at the
  call and at the run's end, recorded, and offered by each kind of runner.

### Modified Capabilities

- `runner-protocol`: the `step-tools` capability, run start's `outputs` and the result event's `outputs`.
- `runner-tools`: the SDK's tools are the seven file tools plus the step tools; an unknown tool's error names the
  tools offered.
- `step-references`: a reference may name an actor step's declared output.
- `flows`: an actor step reads back with its outputs, and its folder holds `output.json` when its actor declares
  outputs.
- `claude-code-runner`: the troupe MCP server offers `Steps` and `Output`, and starts whenever a troupe tool is
  offered.
- `scripted-runner`: a script's result can carry outputs.
- `openai-runner`, `ollama-runner`, `mistralrs-runner`: the tools listed in `init` and offered are the SDK's tools
  for the run, step tools included.

## Impact

- `protocol/`: `runner/initialize`, `runner/run-start` and `runner/run-event` schemas, a new
  `runner/step-tools.schema.json`, `config/actor.schema.json`, `events/run-ended.schema.json`,
  `performance/step.schema.json`, `CHANGELOG.md`.
- `packages/troupe-plugin-sdk`: `tools.py` (Steps, Output), `declaration.py`, `runner.py`, `defaults.py` (limits).
- `packages/troupe`: config checks for actor outputs and references, the runner host (capability, run start),
  outcome derivation (output check), run end recording, `briefs.py`, perform/rehearse preparation, the interim
  runner table.
- `plugins/runner-*`: each runner's handshake, tool list and result; Claude Code's MCP server and permissions;
  the scripted runner's script schema.
- Docs: actors, build-a-flow, the runner contract and events references, the glossary's step entries.
- After merge, an infrastructure PR adds `step-tools`' Purpose to `oob/troupe-spec-purposes.json`.
