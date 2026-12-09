# Tasks

## 1. What must stay the same, held before anything changes

- [ ] 1.1 Move main's question checker (`core/questions/shape.py` as it is) into the tests as the oracle, and write a
  hypothesis test that generates questions (valid, and each malformation: unknown field, bad headline, blank synopsis,
  bad detail item, missing or bad answer, bad recommendation shape, rationale, answer, `to`) and asserts the production
  checker returns exactly the oracle's problems, in order (design, must-stay 1).
  - Verify: it passes on main before the move (oracle against itself through `shape.problems`), and after it.
- [ ] 1.2 Capture run start's `pausing` JSON for `wait` and `wait-until`, and the SDK's error text for their malformed
  calls, from main into a fixture test (must-stay 4); a test that a run with no outputs and no `ask` gets no `zone`
  (must-stay 5).
  - Verify: both pass on main before any change, committed first.

## 2. The question checker in the SDK

- [ ] 2.1 `troupe_plugin_sdk/questions.py`: `Problem`, `ROLES`, `HEADLINE_MAX`, `FIELDS`, and `problems(question, *,
  recording, prefix)` in the standard library, with the rules of design D2. Core's `questions` re-exports the
  constants, and `shape.problems` calls it.
  - Verify: 1.1's oracle test, main's existing shape and config tests unchanged, and a test that each SDK constant and
    pattern matches `question.schema.json` (`maxLength`, `enum`, patterns).

## 3. ask mid-step: the declaration and the contract

- [ ] 3.1 `ask.json` gains `midStep.inputs` (six shaped fields, `recommendation` required, agent-facing descriptions);
  `tools.mid_step()` includes `ask` (design D1).
  - Verify: tools' "A declaration's midStep says…" and "ask's mid-step inputs…" scenarios; actors' tools-list
    scenarios (`[ask]` accepted, `[wait-for]` refused naming wait, wait-until and ask).
- [ ] 3.2 Protocol: `run-start`'s pausing input as typed or shaped (`shape`, `schema`); `zone`'s description and
  dependency; `run-event`'s paused `input` taking any JSON for a shaped input. SDK `PausingInput` reads both forms
  (design D3, D4).
  - Verify: protocol strictness tests (a shaped input without `schema` refused), the SDK types-against-schemas test.
- [ ] 3.3 Core: `tools.pausing_tool("ask")` builds shaped inputs with each shape's schema resolved in full (a resolver
  over troupe's own schemas); the host sends `zone` when `ask` is offered, and a request offered `ask` on a machine
  with no nameable zone is refused `environment.zone-unknown` before it starts.
  - Verify: runner-protocol's "A pausing tool's shaped input carries its schema" and "Run start carries the actor's
    declared outputs" scenarios; a test that the resolved schema has no `$ref`; 1.2 still passes.

## 4. The SDK checks an ask call

- [ ] 4.1 `tools.py`: `_pausing_definition` uses a shaped input's schema; `_check_pausing` checks a tool with shaped
  inputs with `CHECKS["ask"]` (unknown fields with the limit hint, required with the recommendation wording, then
  `questions.problems(prefix="")`, every problem in one error); a run start with an unchecked shaped pausing input is
  a protocol error (design D3).
  - Verify: runner-tools' "An ask call is checked whole…" and "A model is told an ask's inputs in full"; questions'
    recommendation, malformed, director-only and no-limit-in-the-call scenarios at the SDK level; plugin-sdk's two
    scenarios; the turn rule with `ask` beside `Read` and beside `wait`.
- [ ] 4.2 Core's host re-check: `mid_step_inputs` takes shaped inputs (validated against their shape, kept as
  `Shaped`) and, for `ask`, runs the checker with troupe's recording; `pause_problem` reports a bad one.
  - Verify: runner-protocol's "The host re-checks an ask it's paused on".

## 5. Config: the actor's questions

- [ ] 5.1 `config/actor.schema.json` gains `questions: {to, timeout, onTimeout}`; `actor_problems` checks them with
  the theatre's helpers, `never` allowed for `timeout` (design D6).
  - Verify: config's "An actor's question settings are checked when they're set" scenarios; actors' "An actor sets
    the role and limit…" (set, and not applied to a flow's ask step); the config schema reference regenerated.
- [ ] 5.2 `question.schema.json`: `toSource` gains `call` and `actor`; `timeoutSource` and `onTimeoutSource` gain
  `actor`. `limits.resolve` takes an actor layer; `record` reads and writes the new sources.
  - Verify: questions' layer scenarios for an agent (default, actor, call, actor's limit, `never`); must-stay 2 (a
    flow's ask step's sources unchanged, in its existing tests).

## 6. Recording the pause

- [ ] 6.1 `plan_steps`/`_Ready` carry the actor's `questions` from config at the performance's start; `ToolContext`
  gains the actor layer; `ask.start` takes the call's `to` (source `call`) and the layers (design D5, D6).
  - Verify: questions' "An agent can ask a question mid-step" scenario (the recorded pause's cue, by the agent), and
    the theatre edited while waiting reading config at the start.
- [ ] 6.2 `parts.mid_step_pause` and `run_parts`: an `ask` that gives `Failed` ends the run `failed` with its notice
  rather than raising (design D5).
  - Verify: pauses' "A recommendation that stops fitting as it's recorded fails the run", with a clock that crosses
    midnight between the runner's check and troupe's.

## 7. Answering, resuming, discarding

- [ ] 7.1 The aggregate: an answer closes an actor's pause; `pause()` after an answer; `end()` after an answered pause
  (design D7).
  - Verify: aggregate tests for each order allowed and still refused (an answer to a wait, a resume of a question, an
    end before the answer, an answer after the end).
- [ ] 7.2 `flow_asking`: `Answer` on an agent's run emits `Run.Answered` and `Continue("re-enter", {run, output})`;
  `Resume` after the deadline with `recommendation` records troupe's answer and re-enters (design D7, D8).
  - Verify: questions' "Answering an agent's question carries the agent on" (both scenarios), "After the deadline, an
    agent's question takes its recommendation"; pauses' "carried on by its answer" scenarios; `--rehearse` of both
    records nothing; Ctrl-C before recording leaves it open; must-stay 3 (flow ask tests unchanged).
- [ ] 7.3 `onTimeout: fail` for an agent's question, as the owner decides on D9 (recommended: notice, runner end
  `failed`, performance `failed`, scratch removed; the aggregate allows that end only after the notice).
  - Verify: questions' "After the deadline, an agent's question can fail its step"; the aggregate refusing a failed
    end without the notice.
- [ ] 7.4 Discard while an agent's question waits ends the run `cancelled` and removes its scratch, as for a wait.
  - Verify: a discard test for an agent's question.

## 8. Showing it

- [ ] 8.1 Perform's stderr and stdout, status (the performance's line, the questions list's JSON `actor`), `troupe
  question` ("Asked by: writer, at step k/n…", `question-result.actor`) (design D10).
  - Verify: questions' "An agent's question is shown…" perform and question scenarios; client-protocol's "An agent's
    open question names its actor"; must-stay 7 (existing status and question tests unchanged).
- [ ] 8.2 Logs: `loggedAnswer` (`run-answered`) in `client/run`, `logs-result` and `logs-update`; the pause entry
  shows an answer cue's headline and role; the CLI renders both; a run summary's `pause.answered` for an actor's run.
  - Verify: client-protocol's "A log with an agent's question"; questions' log scenario; following sees the entry.

## 9. The scripted runner

- [ ] 9.1 A script's `tool` step calling `ask`, checked by the SDK; `resumed` comparing `answer` as given and `by`,
  `role`, `reason` as text (design D11).
  - Verify: scripted-runner's "A script can ask mid-step" scenarios, and its script schema.

## 10. End to end and docs

- [ ] 10.1 #654's example end to end, through the CLI: writer (`tools: [ask]`, scripted) asks "Keep the v1 flag or
  drop it?" recommending drop; `perform` exits 4 with the lines; the clock moves two days; ada runs `troupe answer
  <id> drop --reason "nobody uses it"`; writer's script checks the answer and finishes; the performance ends; status,
  question (before) and logs (after) read as the specs say.
  - Verify: the test passes; a second end-to-end test asks twice (a malformed call, then a valid one) and pauses only
    once.
- [ ] 10.2 Docs: `docs/the-company/escalation.md` gains "An agent asking mid-step" (the example, the recommendation,
  malformed questions, the layers, limits from config); the actor schema docs (`tools: [ask]`, `questions`) in
  roles-and-actors and the config schema reference; the CLI reference's `question`, `answer` and `status` mention
  an agent's question.
  - Verify: the docs build and link checks in `scripts/check.py`; the config reference regenerated matches.
- [ ] 10.3 The full check passes (`uv run scripts/check.py`, with the slot), and `openspec validate mid-step-ask
  --strict`.

## Workflow follow-up

- Draft PR closing #654; act on Claude's review; mark ready; `/openspec-archive-change` before ready-to-queue.
- If #655 merges first, rebase and re-run the full check.
