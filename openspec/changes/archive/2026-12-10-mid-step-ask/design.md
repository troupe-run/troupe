# Design: mid-step-ask

## Context

See proposal.md for why. On main:

- **Questions** (#651, #652). `core/questions/shape.py` checks a question as asked: each part against its `$defs`
  entry in `question.schema.json` (jsonschema), then the rules a schema can't phrase (a headline alone, the
  recommendation as a valid answer, via the SDK's `values.parse`). Its problems name the field and what's valid,
  never the value. Config's tool-step check calls it for an `ask` step through `tools.checker("ask")`.
  `core/tools/ask.py`'s `start` resolves `to` (step, theatre, default), the limit (`limits.resolve`: step, theatre,
  none; `onTimeout` step, theatre, `fail`), each `ref`, and the recommendation with the machine's clock and zone, and
  returns `Pause(AnswerCue(question))`, or `Failed` with `question.no-longer-fits`.
- **The asking phase** (`flow_asking.py`): `Answer` emits `Run.Answered` and the ask run's `end_tool`, then
  `Continue("carry-on")`. `Resume` is refused before the deadline; after it, takes the recommendation (troupe's
  `Run.Answered`) or fails the step (`question.timed-out` notice, `end_tool` failed, performance failed). Every branch
  assumes a tool's run.
- **Mid-step pauses** (#653). `ask.json` has no `midStep`, so `actors.<n>.tools: [ask]` is refused. A pausing tool's
  mid-step inputs are typed fields only (`PausingInput {description, required, value}`). The SDK's `Tools.call`
  checks a pausing call (`_check_pausing`) and returns an error result for a malformed one, in the same turn; only a
  valid call pauses ("A malformed call doesn't pause", pauses spec). The host re-checks the paused call
  (`pausing.pause_problem` → `tools.mid_step_inputs`) and treats a bad one as a protocol violation. `parts.run_parts`
  records each pause (`mid_step_pause`, which runs `running.start` on the call's inputs and treats `Failed` as a
  fault), carries on at once when it's due, and stops otherwise. `flow_paused._resume` on an actor's run emits only
  `Run.Resumed` and `Continue("re-enter", {run, output})`; `reentry`/`carry_on` run the step's next part with the
  output as the call's result.
- **The aggregate**: `pause()` takes an actor's pause with a cue of any kind; `answer()` requires `waiting_for ==
  "answer"`; `end()` (an actor's run) refuses a last pause with no resume. Nothing records an answer cue on an actor's
  run yet.
- **Run start's `zone`** is sent only with `outputs` (host.py: `zone=request.zone if outputs else None`).
- **The SDK** is standard library only, with no jsonschema.

## Goals / Non-Goals

**Goals:**

- An agent asks with the same question shape a flow's `ask` step writes, checked by the same code, and a malformed
  one costs it a turn, never the run.
- Answering an agent's question is the same command, decided by the same phase, as answering a flow's; what follows
  is a re-entry, as a mid-step wait's resume is.
- Nothing a flow's `ask` step, a mid-step wait or config's existing checks do changes (the list below), and tests
  hold each to main's behaviour.

**Non-Goals:**

- Claude Code actors, as first planned: its runner didn't accept `resume`. #655 landed first, and its runner takes any
  pausing tool through its own hook, checked by the plugin SDK, so `ask` reaches it with no change here. The owner
  chose (2026-12-10, on the rebase) to let it, with a stand-in test of the runner; a runner that can't resume still
  refuses `tools: [ask]` with `actor.cannot-pause`, as for `wait`.
- A flow's actor step setting `questions` (the owner placed the actor layer between the call and the theatre; a step
  layer for mid-step questions isn't asked for).
- `question.json` in an actor step's history folder, or the next step's brief naming the question: the answer went to
  the agent that asked, and the run's log holds it.
- Passing a question on when it times out (#148), or waking at the deadline (#63).

## What must stay the same

Each item is held by a test that passes on main before the change and on the branch after it (tasks 1.x), so a
regression shows as a failing test, not a reading of the code (learned--differential-test-rewrites).

1. **Config's refusals of a flow's `ask` step** are the same problems, in the same order, with the same `field`,
   `problem` and `valid` text, for any `with` (the checker's move, D2). Held by a property test comparing the moved
   checker with main's implementation, kept in the tests as the oracle, over generated questions (valid ones and each
   kind of malformation), plus main's existing example tests unchanged.
2. **A flow's `ask` step's recorded question** is unchanged: `toSource` is `step`, `theatre` or `default`,
   `timeoutSource` `step` or `theatre`, `onTimeoutSource` `step`, `theatre` or `default`. An actor's `questions`
   never reaches a tool step (an `ask` step has no actor).
3. **Answer, resume and discard of a flow's `ask` step** record the same batches, lineages, outputs and results, and
   print the same lines.
4. **`wait` and `wait-until` mid-step**: run start's `pausing` for them is byte-for-byte the same JSON; a malformed
   call's error text is the same; their pause, resume and logs are the same.
5. **Run start's `zone`** is absent for a run with no outputs that isn't offered `ask`, as now.
6. **Config's other refusals**: `tools: [wait-for]`, an unknown tool, a duplicate, and the theatre's `questions`
   settings refuse with the same messages. `tools: [ask]` changes from refused to accepted, deliberately.
7. **Status, `troupe question` and logs** for a flow's question and for a mid-step wait read as now.
8. **Each runner's conversation format** (`format: 1`) and the scripted runner's `tool` step for `wait` are unchanged.

## Decisions

### D1. `ask` gains `midStep`, with shaped inputs and a required recommendation

`ask.json` gains `midStep.inputs`: the same six fields as `inputs`, shaped by the same `$defs`, with `recommendation`
required (#126 Q7 rule 7) beside `headline` and `answer`. Each `description` is written for an agent ("The answer you
recommend, which must itself be a valid answer, and why: required when you ask"). `timeout` and `onTimeout` aren't
inputs, so an agent can't set a limit (#652).

`tools.mid_step()` then includes `ask`, so `actors.<n>.tools: [ask]` and a step's `tools: [ask]` are accepted, and
`mid_step_problem`'s list of what can be listed names `ask`. `wait-for` stays refused.

### D2. One question checker, in the SDK

The question's rules move from `core/questions/shape.py` to a new SDK module, `troupe_plugin_sdk/questions.py`,
standard library only, so a runner can check an agent's call in the same turn (the pauses spec: a malformed call
doesn't pause). `shape.problems` becomes a call to it, keeping its signature and its `Problem` type (re-exported),
so config, `ask.start` and every caller are untouched.

- **What moves:** the field set, the headline (one line, 1 to 120 characters, no control character, no surrounding
  whitespace), synopsis and rationale (not blank), detail (a non-empty list; each item exactly one of `text` not
  blank, `url` http or https, `path` relative with no `..` part, `ref` `performance` or `diff`), the answer
  declaration (`values.read_declaration`, already the SDK's), the recommendation (its shape, then `values.parse`),
  and `to` (`ROLES`). The checks the schema expressed are written in Python against the schema's own definitions:
  `HEADLINE_MAX`, `ROLES` and the patterns move to the SDK, and core's `questions` re-exports them.
- **Held to the schema:** a test reads `question.schema.json` and checks each SDK constant and pattern against it
  (`maxLength`, `enum`, each item's `pattern`), and the property test of D2's must-stay item 1 compares the SDK's
  verdict and wording with main's jsonschema-based checker, which moves into the tests as the oracle. A third test,
  already on main, checks the schema and the checker agree on everything the schema expresses; it now runs against
  the SDK.
- **`problems(question, *, recording, prefix)`** as now. The agent's form uses `prefix=""`, so an error names
  `synopsis`, not `with.synopsis`.

- *Alternative:* keep the checker in core and let the runner pause on any `ask` call; troupe then checks it and, if
  malformed, records the pause and carries on at once with an error result. Rejected: it breaks the contract that a
  runner pauses only on a call it found valid (runner-protocol), restarts the runner for each malformed question, and
  needs a pause with no cue in the event schema.
- *Alternative:* a second checker in the SDK, held to core's by the property test. Rejected: two checkers to keep
  in step for every later question rule, where one is enough.

### D3. A shaped pausing input, and checking an `ask` call

`run-start.schema.json`'s pausing input becomes a `oneOf`:

- typed, `{description, required, value}`, as now;
- shaped, `{description, required, shape, schema}`: `shape` is the field's `$id` and `schema` the JSON Schema troupe
  carries for it, given in full with every `$ref` resolved, so a runner can hand it to a model without fetching
  anything. `tools.pausing_tool` builds it from the declaration (a small resolver over troupe's own schemas, which
  aren't recursive).

The SDK's `PausingInput` reads both forms. `_pausing_definition` gives a shaped input's `schema`, with its
description, as the property's schema.

`_check_pausing` gains the shaped path. A pausing tool with a shaped input is checked by the SDK's checker for that
tool: a table, `CHECKS = {"ask": questions.call_problems}`. A run start offering a pausing tool with a shaped input
and no checker is refused as a protocol error (the runner can't check what it would pause on). For `ask`:

1. the input object's keys, as for any pausing tool: an unknown one is an error ("ask doesn't take timeout"), and for
   `timeout` or `onTimeout` it adds "a time limit comes from config: the actor's or the theatre's questions.timeout
   and questions.onTimeout";
2. a missing required input: "ask needs recommendation: the answer you recommend and why. An agent's question
   always brings one";
3. then `questions.problems(given, recording=..., prefix="")`, every problem listed in one error result, each as
   `<field> <problem>; valid: <valid>`.

The recording is run start's `zone` (D4) and the SDK's clock. A valid call returns `PauseStep` with its input as
given; the turn rule (one pause per turn) applies as for any pausing tool.

The paused result's `pause.input` holds the call's inputs as given; `run-event.schema.json` widens each value from
"a string or a number" to any JSON for a shaped input. The host's re-check (`pause_problem` → `mid_step_inputs`)
takes a shaped input: it validates it against its shape, then, for `ask`, runs the same checker with troupe's
recording. A call it refuses is a protocol violation, as now: the runner paused on a call it hadn't checked. The fit
of a recommendation whose answer type reads the clock or the zone (`date`, `time`, `datetime`) is left out of that
re-check: the runner read it in run start's zone a moment before, perhaps across midnight, so troupe's record decides
it (D5). Any other recommendation's fit (a choice's label, a number's bounds) is re-checked, since no clock can change
it.

### D4. Run start's `zone` when `ask` is offered

The host sends `zone` when the run has outputs or is offered `ask` (`zone=request.zone if outputs or asks else
None`), and the request carries the machine's zone for either. A recommendation's `today` is read in it, as the
answer will be. The run-start schema's description and its `dependentRequired` say so. A run offered `ask` on a
machine whose zone can't be named is refused before it starts, `environment.zone-unknown`, as a flow's ask is when
it's asked.

### D5. Recording the pause: an answer cue on an agent's run

`parts.mid_step_pause` calls `running.start("ask", inputs, context)` as for any pausing tool. `mid_step_inputs`
returns a shaped input as `Shaped(shape, data)`, so `ask.start` reads it as it reads a step's `with`, and
`call.input` records each as `{shape, data}`, as a tool step's start records its inputs.

`ToolContext` gains the actor layer (D6) and the call's `to` is the call's own. `ask.start` gives:

- `Pause(AnswerCue(question))`: recorded as the actor form of `Run.Paused`, by the agent, with the answer cue
  holding the recorded question. The run waits; perform stops with exit 4 (`run_parts`' `waiting`).
- `Failed` (`question.no-longer-fits`): the recommendation fitted in the SDK's check and no longer fits at troupe's
  check, a moment later, only when the clock crossed a day bound between them. The run ends `failed` with that notice,
  as a flow's ask does, rather than a question being recorded that its own recommendation doesn't fit. `mid_step_pause`
  stops treating `Failed` as a fault, and `run_parts` ends the run with the notice. That window is the time between a
  model's call and troupe's receipt of the paused result.

A mid-step ask is never due at once: `MidStepPause.output` is None.

### D6. The layers: the call, the actor, the theatre, the default

`config/actor.schema.json` gains `questions: {to, timeout, onTimeout}`, the forms the theatre's take, with `never`
allowed for `timeout` as on a flow's step (an actor overrides the theatre, as a step does; the theatre refuses
`never` because unsetting says it). `kind_checks.actor_problems` checks them with the theatre's helpers, naming
`actors.<n>.questions.<field>`.

- **Role** (`ask.start`): the call's `to` (source `call`), else the actor's `questions.to` (`actor`), else the
  theatre's (`theatre`), else `director` (`default`). A flow's `ask` step keeps `step`, `theatre`, `default`.
- **Limit** (`limits.resolve`): gains the actor's pair as a layer between the step's and the theatre's. A tool step
  passes no actor layer; a mid-step ask passes no step layer. `timeoutSource` gains `actor`, and `onTimeoutSource`
  gains `actor`.
- **Sources in `question.schema.json`**: `toSource` gains `call` and `actor`, `timeoutSource` and `onTimeoutSource`
  gain `actor`. Additive.
- **From config at the performance's start**, as the theatre's is: the paused step's `_Ready` carries the actor's
  `questions`, read by `plan_steps` from `config_at`.
- **The cross-check** of question-timeouts D3 ("a limit that takes a recommendation needs one") needs nothing for an
  actor: an agent's question always has a recommendation. Setting an actor's `onTimeout: recommendation` is never
  refused for it.

### D7. Answering an agent's question: the asking phase, re-entering

`fold` already gives `asking` when the latest run's open pause has an answer cue, whatever its kind. `flow_asking`
branches on the asked run's kind, as `flow_paused._resume` does:

- **`Answer`** on an agent's run: the same holder check and parse, then `Run.Answered` (the person's lineage, their
  reason), and `Continue("re-enter", {run, output})` with the ask's output (`answer`, `reason`, `by`, `role`) as the
  call's result. No `end_tool` and no performance end: the run's next part ends it.
- **The aggregate**: `answer()` closes an actor's pause, as `resume()` does; `pause()` after an answer is allowed;
  `end()` allows an actor's run whose last pause was answered. An answer to an agent's question is never followed by
  `Run.Resumed`.
- **`carry_on`'s `re-enter`** is unchanged: it reads `output` from the decision, whichever command made it.
- **`troupe answer`'s result and printing**: as `troupe resume`'s re-entry is: it drives the step's next part and the
  rest, exiting as perform would.

### D8. After the deadline: taking the recommendation

`Resume` after the deadline with `onTimeout: recommendation` records troupe's `Run.Answered` (troupe's lineage, the
reason `no answer by <until>; took the recommendation`) and re-enters with that output, `by` naming troupe's actor.
The run's next part is recorded under the person who resumed, as the question-timeouts design has the run's end. The
recommendation is checked again with the resuming machine's clock first; one that no longer fits fails the step (D9).

### D9. After the deadline: `onTimeout: fail` fails the step

Owner decision, 2026-12-10 (through the coordinator; option A of two): **fail the step**, as for a flow's ask.
Resume records the `question.timed-out` notice (troupe), the agent's run's runner end `failed` (the person's lineage, no outcome fields
beyond the outcome, as discard's `cancelled` is), and the performance's end `failed`. The scratch directory is removed
as discard removes it, and the work waits for accept or discard: before deciding while it holds the performance's claim,
resume captures the run's changes as perform does at a run's end (its worktree's diff, with the shared changes its
parts recorded), and its failed end carries them, so accept can apply them (review of #740). A rehearsal captures
nothing. Run.Ended's schema allows `changes` with an outcome of a tool's shape for this. The aggregate's `end()` allows a `failed` end of an
actor's run paused on an answer cue only after that notice, as `end_tool` does for a tool's (question-timeouts D8).

- *Alternative (option B, not chosen):* carry the agent on with an error result (`isError: true`, "no answer by
  <deadline>"), letting it decide. Rejected: `fail` would then fail nothing, and status and the docs would need a third
  meaning for it.

### D10. Showing it: perform, status, `troupe question`, logs

- **Perform's stderr** for a mid-step ask: `troupe: step 1/2 writer called ask: waiting for an answer from
  director`, the mid-step form (`called <tool>`) with the question's ending. Standard output: the headline, `troupe
  question <short>` and `troupe answer <short> <value> --reason TEXT`, as a flow's ask prints. `perform-update`'s
  `Paused` already carries `actor`.
- **Status**: the open questions list is unchanged in form (`step 1/2 asks director: "..."`), and its JSON entry gains
  `actor` for an agent's question. The performance line uses the perform form above; its cue carries `actor`.
- **`troupe question`**: "Asked by: writer, at step 1/2 of flow release, <when>". `question-result` gains `actor`.
- **Logs**: the pause entry (`loggedPause`, `run-paused`) already shows the cue; for an answer cue it shows the
  question's headline and role. A new entry kind, `loggedAnswer` (`run-answered`: `by`, `at`, `role`, `answer`,
  `reason`, `recommended`), shows the answer in order among the run's events, before the next part's `init`. A tool's
  run has no events, so a flow's ask keeps showing its answer from its summary, as now.
- **Run summary** (`client/run`): an agent's run's `pause` gains `answered` as a tool run's has.

### D11. The scripted runner

A script's `tool` step may call `ask` with its input, offered in `pausing`: the SDK's check applies (a malformed one
is an error result, which the step's `expect` can name), and a valid one pauses. Its `resumed` may name `answer`,
compared with the answer's typed value (a choice's is its list of labels, `["drop"]`), and `by`, `role` or `reason`
as text. This is what the
end-to-end tests drive.

### D12. Tests

- **Must-stay (1.x)**: the oracle property test (item 1); run start's `pausing` JSON for `wait` and `wait-until`
  captured on main and compared (item 4); `zone` absent (item 5); existing config, answer, resume, status and logs
  tests run unchanged (items 2, 3, 6, 7, 8).
- **SDK**: the checker's rules, the schema-consistency test, the shaped pausing input, an `ask` call valid and each
  malformation in #654 (missing recommendation, a headline alone, an answer type that doesn't parse, a
  recommendation outside bounds, `to: reviewer`, `timeout` in the call), and the turn rule with `ask`.
- **Core**: the layers (each source, both settings); actor `questions` config refusals; `tools: [ask]` accepted, on Claude Code
  too, and refused on a runner that can't resume (`actor.cannot-pause`); `ask` through the Claude Code runner's stand-in; the host's re-check of an `ask` pause; the day-bound race (D5);
  answer, resume before and after a deadline (both `onTimeout`s), discard, rehearse; status, question and logs.
- **End to end, #654's example**: writer's actor lists `tools: [ask]`; its script asks "Keep the v1 flag or drop
  it?" with a choice of keep and drop, recommending drop ("unused since 0.3"); `perform` exits 4; with the clock moved
  two days on, ada runs `troupe answer <id> drop --reason "nobody uses it"`; writer's script checks the answer it's
  carried on with and finishes; the run and performance end; logs show the question, ada's answer and the end.

## Risks / Trade-offs

- **[The moved checker drifts from the schema]** → the schema-consistency test and the oracle property test; the
  schema stays the published definition, and the oracle keeps main's behaviour as the reference.
- **[A model is given a large schema for `answer`]** → it's the value declaration's nine types, resolved once and
  cached. The runners' APIs take JSON Schema with `oneOf`; none uses strict mode (OpenAI's `strict: False`).
- **[A recommendation's `today` read in the runner, then in troupe]** → the same zone (D4); only a day bound crossed
  between the call and its receipt differs, and that fails the run with a notice naming it (D5).
- **[An answer, not a resume, now closes an actor's pause]** → the aggregate's rules are extended with a test for each
  order they still refuse (an answer to a wait, a resume of a question, an end before the answer).

## Migration Plan

None. Pre-1.0; the new sources and the shaped pausing input are additive, and actors and flows without `ask` behave
as before.

## Open Questions

None. D9 was settled by the owner on 2026-12-10 (option A).
