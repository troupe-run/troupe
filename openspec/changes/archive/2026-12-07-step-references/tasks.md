# Tasks

## 1. Inputs, ids and references in config

- [x] 1.1 `config/flow.schema.json`: `inputs` (name → `value.schema.json` declaration), `id` on both step forms, and
  `with` values as string, number, `inputReference` or `stepReference` (design D1); regenerate `core/config/models.py`
  with `uv run scripts/generate_models.py`. Verify: the schema strictness and config-file tests pass, and a flow file
  with each form validates while `{input: x, step: y}` doesn't.
- [x] 1.2 `core/config/references.py`: reference forms, step-id rules (name rule, unique), input declarations read
  whole through the SDK, and reference checks (exists, earlier, not an actor step, output declared, types fit, D2,
  D3); `flow_problems` calls it; `tool_step_problems` counts a reference as given and doesn't parse it. Tests: every
  config scenario in step-references' "A step may have an id", "A flow may declare typed inputs", "A tool step's
  input can be a reference", "A reference must name something that will be there", "A reference's type must fit the
  input it fills" and "A reference counts as a given input", tools' "A tool step whose input is a reference", a
  choice-fit property (subset and `several` rules), and each refusal repeating no value that isn't a name.
- [x] 1.3 Sweep and merge: a hand edit leaving a bad id, declaration or reference is refused as setting it would;
  `troupe config set flows.<f>.inputs.<i>.type=...` works leaf by leaf; unsetting an input a reference names is
  refused. Tests: the swept-declaration scenario, an unset of a referenced input, and a merge that leaves a dangling
  reference reported as a conflict.

## 2. Perform takes inputs and records them

- [x] 2.1 Protocol: `client/perform-request` gains `inputs`; `events/performance-started` gains required `inputs`;
  error codes `performance.input-refused` and `run.reference-refused` with their details (D4, D5, D6); the Python
  message types and the performance aggregate. Verify: the messages-against-schemas and event-schema tests; the
  commit's `BREAKING CHANGE:` footer gives release-please the protocol's note (its changelog is generated).
- [x] 2.2 `plan.py`'s input parsing (D4): refuse an actor with inputs, an undeclared, missing or repeated input, and a
  malformed value; a choice of several from a repeated name; record the typed inputs with the performance's start.
  Tests: every scenario in step-references' "Perform takes a flow's inputs by name", "A missing or malformed input is
  refused before anything is recorded" and "Only a flow takes inputs", and performances' two new start scenarios,
  each refusal checked to record nothing.
- [x] 2.3 The CLI's `--input name=value` (repeatable, split at the first `=`, a missing `=` a usage error) sent as
  given (D4); docs: `docs/prompt-book/cli.md`. Tests: step-references' "Perform takes a flow's inputs by name",
  client-protocol's "Inputs as given", and the usage error for `--input pr`.

## 3. Resolving references when a step starts

- [x] 3.1 Tool step plans keep references unresolved; `references.resolve` gives typed values from the recorded
  inputs and earlier runs' recorded outputs, checked with `values.check` (D6); perform's tool-run start uses them and
  records them as the run's inputs. Tests: step-references' "A wait that waits as long as the input says" and "A
  step's output carried into the next".
- [x] 3.2 Bounds: input references checked at prepare for every step (refusal records nothing); a step-output
  reference refused at the step's start records the start and a `could-not-start` end with `run.reference-refused`,
  and the flow stops (D6). Tests: both scenarios of "A resolved value is checked against the input it fills", using
  a test-only bounded tool declaration read through the registry's reader.
- [x] 3.3 Resume resolves references from the same records. Test: a flow of wait 1m, then a wait whose `for` is
  the first's output, resumed with `--now`, records the second's `for` as the first's recorded value.
- [x] 3.4 Rehearsal: input references shown resolved, step-output references as `references` (D7) in the rehearsal
  schema, message type and the CLI's rehearsal output. Tests: a rehearsal of each, recording nothing.

## 4. Read-back of every earlier step

- [x] 4.1 `protocol/schemas/performance/step.schema.json` and its `protocol/README.md` row (D8). Verify: the
  protocol strictness tests pass.
- [x] 4.2 `Earlier` gains id, kind, recorded inputs, outputs and status; `history_files` writes `step.json` for every
  earlier step and `inputs.json` when the performance has inputs (D8). Tests: flows' "An actor step read back", "A
  tool step read back", "A tool step's folder", "Reading the performance's inputs" and "No inputs, no file", every
  written `step.json` validated against the schema, and none of the files in a step's diff.
- [x] 4.3 `direction_for` names the performance's inputs (D9). Tests: flows' "A first step told the inputs" and "A
  flow with no inputs".

## 5. Docs and the whole

- [x] 5.1 Docs: `docs/stagecraft/build-a-flow.md` (inputs, ids, references, read-back, with a flow that runs as
  written), `docs/prompt-book/config-schema.md` (regenerated or edited as the page is maintained),
  `docs/the-company/flows.md` where it says steps can't name each other's output. Verify: the docs checks in
  `scripts/check.py` pass, and any tested doc example runs.
- [x] 5.2 End to end: a flow declaring `delay`, steps `{id: first, tool: wait, with: {for: {input: delay}}}`, then a
  wait whose `for` is `{step: first, output: for}`, then a scripted actor that reads `.troupe/performance/` performed
  with `--input delay=0s`. Verify: it completes, the actor reads both `step.json` files and `inputs.json`, and
  `uv run scripts/check.py` passes in full.

## Workflow follow-up

- Draft PR closing #649; act on Claude's review; mark ready; archive on the branch before merge.
- After merge: an infrastructure PR adding `step-references`' Purpose to `oob/troupe-spec-purposes.json`; comment on
  #649 and check its card says Done.
