# Proposal: mid-step-ask, an agent escalates a question with a recommendation

Issue: troupe-run/troupe#654, slice 9 of 0.6.0 ("Cues", under #126). It builds on #651 (`questions`), #652
(`question-timeouts`) and #653 (`runner-resume`). The rules it follows were decided by the owner:
[#126 Q7](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432029962) rules 7 and 9 (a recommendation
is required when an agent asks; a malformed question from an agent is an error result), #126 Q8 (the role layers),
#126 Q9 and #652 (limits come from config, never the call), and the owner's comment on #654 adding the actor layer of
a question's time limit.

## Why

An agent that needs a decision can only guess, or give up. #653 let an agent pause its own run and carry on with its
conversation, and #651 gave troupe questions and `troupe answer`, but only a flow's `ask` step can ask one. The agent
that hits the decision is the one that knows what it needs to know and what it would do, so it should ask, bringing a
recommendation, and carry on with the answer in its own reasoning.

## What Changes

- **`ask` can be called mid-step.** Its declaration gains `midStep`: `headline`, `synopsis`, `detail`, `answer`,
  `recommendation` and `to`, of which `headline`, `answer` and `recommendation` are required. An actor (or a flow's
  actor step) can list `ask` in `tools`, on a runner that can resume; listing it is no longer refused.
- **A recommendation is required**, and must be a valid answer within the answer type's bounds.
- **A malformed question is an error result**, in the same turn: a missing recommendation, a headline alone, an
  answer type that doesn't parse, a recommendation the type refuses, a role other than `director`, or a field the
  question doesn't take (`timeout` and `onTimeout` included, whose error says a limit comes from config). The agent
  can fix it and ask again, and the run doesn't fail or pause.
- **One checker.** The question's rules move into the SDK (standard library only), so a runner checks an agent's call
  with the same code that config uses for a flow's `ask` step. Config's refusals stay word for word what they are now.
- **The runner contract** (protocol version 0, changed in place): a pausing tool's mid-step input may be shaped (a
  JSON Schema troupe gives in full), and run start carries `zone` when `ask` is offered, which a recommendation's
  `today` is read in.
- **The run pauses on the question.** troupe records the agent's run's pause with an answer cue holding the question
  as asked, its role and its limit. `perform` exits 4 and says how to read and answer it. Status, `troupe question`
  and logs show it, naming the actor that asked.
- **`troupe answer` carries the agent on.** It records the answer on the agent's run, then starts its runner again
  for the same run with the conversation and the answer as the call's result, as `troupe resume` does for a wait.
- **The layers.** `to` is the call's, else `actors.<name>.questions.to`, else the theatre's `questions.to`, else
  `director`. The limit is `actors.<name>.questions.timeout` and `questions.onTimeout`, else the theatre's, else none
  and `fail`. The recorded question names each setting's source, which gains `call` and `actor`.
- **After a deadline**, `troupe resume` takes the recommendation (troupe's answer, then the agent carries on) or, with
  `onTimeout: fail`, fails the step as a flow's ask does (pending the owner's confirmation; design D9).
- **Docs:** the escalation page (an agent asking mid-step) and the actor schema (`tools: [ask]`, `questions`).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `questions`: an agent asks mid-step; the recommendation it must bring; its malformed question as an error result;
  the layers with the call and the actor; answering, resuming and discarding a question an agent asked; status,
  `troupe question` and logs for it.
- `actors`: an actor can list `ask`, and gains `questions.to`, `questions.timeout` and `questions.onTimeout`.
- `config`: the actor's `questions` settings, checked when they're set.
- `tools`: `ask` is callable mid-step, with its mid-step inputs.
- `runner-tools`: an `ask` call is checked whole, as a question, before it pauses.
- `runner-protocol`: a shaped mid-step input, and run start's `zone` when `ask` is offered.
- `plugin-sdk`: the SDK's question checker, and shaped pausing inputs.
- `pauses`: an agent's run paused on an answer cue, carried on by an answer rather than a resume.
- `scripted-runner`: a script can ask mid-step, and check the answer it's carried on with.
- `client-protocol`: logs gain an answer to an agent's question, and status and `question` name the asking actor.

## Impact

- `protocol/`: `tool/declaration` (none: `midStep` already takes fields), `runner/run-start` (shaped pausing input,
  `zone`), `runner/run-event` (a paused call's shaped input), `question.schema.json` (sources `call` and `actor`),
  `config/actor` (`questions`), `events/run-answered` (an actor's run), `client/run`, `client/logs-*`,
  `client/question-result`, `client/status-result`, `client/perform-update`.
- `packages/troupe-plugin-sdk`: a new `questions.py`, `runner.py` (shaped `PausingInput`), `tools.py` (checking an
  `ask` call).
- `packages/troupe`: `core/tools/ask.json` and `ask.py`, `core/tools/__init__.py` (mid-step inputs), `core/questions/`
  (the checker's move, the layers), `core/config/` (actor `questions`, `tools: [ask]`), `core/runners/` (run start's
  `zone`), `core/runs/` (the aggregate, the asking phase for an actor's run, re-entering on an answer), the CLI's
  status, question and logs.
- `plugins/runner-scripted`: `ask` in a script.
- Out of scope: Claude Code actors (#655 and #640's session slice), and passing a question on when it times out
  (#148).
