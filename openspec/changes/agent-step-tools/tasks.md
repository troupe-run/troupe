# Tasks

## 1. Contract and schemas

- [ ] 1.1 `value.schema.json`: split each declaration variant into an open base and its closed variant, and add
  `$defs/output` (D1); a test shows every closed variant accepts and refuses the same documents as before, and an
  output accepts `required` and `description` and refuses any other extra field.
- [ ] 1.2 `runner/initialize`: `step-tools` in the capability list; `runner/run-start`: optional `outputs`;
  `runner/run-event` result: optional `outputs`; new `runner/step-tools.schema.json` (D2); the SDK's runner types
  mirror them, checked by the existing schema-mirror tests.
- [ ] 1.3 `config/actor.schema.json` gains `outputs`; `events/run-ended.schema.json` allows `output` on a succeeded
  actor run; `performance/step.schema.json` allows an actor step's outputs; models regenerated
  (`uv run scripts/generate_models.py`); schema tests pass.
- [ ] 1.4 `protocol/CHANGELOG.md` notes the change.

## 2. The SDK

- [ ] 2.1 `values.read_output` and the move of `value_text` into the SDK (core re-imports it); unit tests for each.
- [ ] 2.2 `Declaration` reads run start's `outputs`; `ToolLimits` gains the Steps limits with named defaults; tests.
- [ ] 2.3 `Steps` in `Tools` (D3): list, one step by id or `#n`, cut values, the first step's empty list, an
  unreadable `step.json` noted; tests against real `step.json` files written by core's `history_files`.
- [ ] 2.4 `Output` in `Tools` (D4): offered only with outputs, each form parsed, wrong type and unknown name as error
  results, last value wins; `outputs_data()`; `names()` per instance; unknown-tool error lists what's offered; a
  hypothesis test that an accepted value always reads back with `read_value` and passes `check`.
- [ ] 2.5 The SDK's `Steps`/`Output` definitions are tested against `runner/step-tools.schema.json`.

## 3. Runners

- [ ] 3.1 Anthropic, OpenAI, Ollama, mistral.rs: accept `step-tools`, list the run's tools in `init`, send
  `outputs` with the result; each runner's tests updated for the new tool list and an output carried.
- [ ] 3.2 Claude Code (D6): MCP server always configured with `step-tools`, offers `Steps`/`Output`, writes the
  outputs file; runner reads it into its result; permission rules; `allowedTools` refusal covers the new tools;
  tests for the server and the runner.
- [ ] 3.3 Scripted (D7): accepts `step-tools`; `tool` steps can call `Steps` and `Output`; a result's `outputs` sent
  as written; options schema updated; tests.

## 4. Core

- [ ] 4.1 Config: actor `outputs` checked when set and swept (names, declarations), refusal names actor, output and
  field; tests for set, sweep and a bad type.
- [ ] 4.2 The runner host offers `step-tools`, sends `outputs` in run start when accepted; a run whose actor declares
  outputs on a runner that didn't accept it ends `could-not-start` with `run.step-tools-unsupported`; a result with
  outputs when run start had none is a protocol violation; tests with the scripted runner.
- [ ] 4.3 The interim table's `step_tools`; perform and rehearse refuse an actor with outputs on a runner without it
  (`perform.runner-lacks-step-tools`) before recording anything; test with a table entry patched to false.
- [ ] 4.4 Outcome (D8): the output verdict for an ok result (`run.output-missing`, `run.output-refused`); a
  succeeded run records `output`; tests for missing required, optional unset, refused value, unknown name.
- [ ] 4.5 Read-back and briefs (D10): `Earlier` carries actor outputs; `step.json` and `output.json`; the brief's
  outputs line; tests validate written files against `step.schema.json`.
- [ ] 4.6 References (D11): a reference to an actor step's declared output is checked for fit and resolved from its
  run's end; an unset optional output ends the step `could-not-start`; tests for each scenario in the
  step-references delta.
- [ ] 4.7 An end-to-end test: a flow of writer (scripted, sets `pr` with `Output`), a tool step taking
  `{step: write, output: pr}` (a test-only tool with a number input), and a scripted step calling `Steps`, checked
  through `troupe perform`.

## 5. Docs

- [ ] 5.1 Actors (outputs, `Steps` and `Output`), build-a-flow (referencing an actor's output), the runner contract
  reference, the events reference, and the glossary's step entries; `uv run scripts/check.py`'s docs gates pass.

## 6. Verify

- [ ] 6.1 `openspec validate agent-step-tools --strict` passes, and the full `uv run scripts/check.py` passes (run
  with the orchestrator's slot).

## Workflow follow-up

- Draft PR closing #650; act on Claude's review; archive on the branch; `openspec validate --specs --strict` and the
  size gate after archiving.
- After merge: comment on #650; infrastructure PR adding `step-tools`' Purpose to `oob/troupe-spec-purposes.json`.
