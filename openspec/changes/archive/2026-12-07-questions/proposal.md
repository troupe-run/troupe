# Proposal: questions: a flow asks a role, and `troupe answer` carries it on

Issue: troupe-run/troupe#651, slice 6 of 0.6.0 ("Cues", under #126). It builds on #647's tool steps and pause
(`pause-and-resume`) and uses #646's typed values (`value-types`). The rules were decided by the owner on 2026-12-05,
on #126:
[Q6](https://github.com/troupe-run/troupe/issues/126#issuecomment-7431858533) (cue, question, escalation),
[Q7](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432029962) (what a question holds) with its
[types revision](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432174445) and
[yes-no](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432204016),
[Q8](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432050282) and its
[layers](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432084497) (who a question goes to), and
[Q10](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432183643) (reading and answering).

## Why

A performance can wait for a time, but it can't yet wait for a decision. Until it can, a flow can't stop and ask
someone a question. `ask` is the cue every later slice needs: time limits on questions, an agent asking mid-step,
passing a question on, and gates moving onto questions. It needs a question format with a published schema, a role
to send the question to, and a way for a person to read the question and answer it.

## What Changes

- **The question's shape**, as a published schema (`protocol/schemas/question.schema.json`):
  - a headline (one line, up to 120 characters, required);
  - at least one of a synopsis and detail, where detail is a list of items, each text or a link (a URL, a path in
    the worktree, or a troupe reference);
  - the answer's type, one of #646's eight;
  - an optional recommendation: an answer plus its rationale, which must itself be a valid answer;
  - the role it's for (`to`).

  A malformed question is refused when the flow is set or swept, naming the step, the field and what's valid.
- **The gate test case:** the format expresses a gate with nothing gate-specific: a `choice` of Keep / Discard,
  each option with its consequence. A test holds it, and gates stay as they are.
- **The tool contract gains a shaped input**, since a question's parts aren't typed values. A declared field takes a
  typed value (`value`), as today, or JSON checked against a published schema (`shape`).
- **`ask` is available.** It's the second of the four tools, declared in the contract's shape. Its run pauses on a
  cue of a new kind, `answer`, which records the question as asked: its role and where that role came from, and its
  recommendation checked against the answer type as of when it was asked. Its output, and so the next step's brief,
  is the answer, its reason, who answered and in which role.
- **Who a question goes to:** `to`, resolved through config's layers. The step wins over the theatre, which wins over
  the built-in default, `director`. The question records the role and its source (`step`, `theatre` or `default`).
  A role that's present but invalid (anything but `director` in 0.6.0) is refused when it's set, naming `director`.
- **A theatre-wide config layer:** a new config kind, `theatre`, which holds defaults for the whole theatre. It's
  projected to `.troupe/theatre.yaml` with its own schema, and its first setting is `theatre.questions.to`.
- **`troupe question <id>`** shows the whole brief: the headline, synopsis and detail (links as links), the answer's
  type with its options and their consequences, the recommendation with its rationale, the role, who asked and
  when. `--json` gives the same data. A question is named by its performance or any of its runs.
- **`troupe answer <id> <value> --reason "…"`** answers the question, with the value parsed by its type. A choice is
  answered by an option's label, `--choice` (repeatable) gives several labels, `--other "…"` gives free text when
  `other: allowed`, and `--recommended` takes the recommendation. A wrong value is refused, naming what's valid,
  and so is a missing reason. Answering records the answer and the ask run's end, then carries the performance on
  in the foreground, printing and exiting as `perform` does (0, 1, 4 or 130). `--rehearse` checks the answer and
  records nothing. A question is answered once, only in its performance's home, and only by a holder of its role.
- **While a performance asks:** `resume` is refused, naming `troupe answer`. Approve, reject and accept are refused
  as they are while paused, naming `troupe answer` and `troupe discard`. Discarding works as it does for a paused
  performance.
- **Status lists open questions first**, before open cues and runs:
  `01JD6  review  step 1/2 asks director: "Ship the writer's change to reviewers?"`. A waiting performance's line
  says `step 1/2 ask: waiting for an answer from director`.
- **Lineage:** the question is recorded in `Run.Paused`'s `answer` cue. The answer is a new event, `Run.Answered`,
  whose lineage names who answered, with their reason, and whose payload holds the typed answer and the role they
  answered in.
- **The flow decider** gains the `asking` phase and the `Answer` command, decided as its other phases and commands
  are (#124 D10).
- **BREAKING** (protocol, under the pre-1.0 rule in `contributing/releasing.md`):
  - new events and schemas: `Run.Answered`, `question.schema.json`, `config/theatre.schema.json`;
  - changed schemas: `Run.Paused`'s cue gains the `answer` kind, a tool declaration's field gains `shape`, and the
    flow file's `ask` step;
  - new client messages: `question` and `answer`;
  - status, run summaries and perform's `Paused` update carry a question;
  - new error codes.
- **Docs:** `docs/the-company/escalation.md` is rewritten: troupe defines no research steps, and an agent's
  instructions can tell it to research first. Also the glossary's question and escalation entries, flows and
  build-a-flow, the CLI reference, the config schema reference and the events reference.

## Capabilities

### New Capabilities

- `questions`: covers
  - the question's shape and its schema;
  - `ask` as a tool step, its cue and its output;
  - who a question goes to, and how that's recorded;
  - `troupe question` and `troupe answer`, with their refusals and carrying on;
  - the asking phase in the flow decider;
  - status and logs for an open or answered question.

### Modified Capabilities

- `tools`: a declared field takes a typed value or a shaped input; `ask` is available beside `wait`.
- `pauses`: a cue has two kinds, a time or an answer; resume is refused while a performance asks; a paused run's
  pause ends with a resume or an answer.
- `config`: config's kinds gain `theatre`, which is one group of theatre-wide defaults, starting with
  `questions.to`.
- `config-files`: the theatre's settings are projected to `.troupe/theatre.yaml`, which is a known file kind.
- `client-protocol`: run summaries, status and perform's updates carry a question and its answer; `question` and
  `answer` are protocol calls.
- `user-docs`: the glossary's question and escalation entries.

## Impact

- `protocol/`:
  - new: `schemas/question.schema.json`, `events/run-answered`, `config/theatre.schema.json`,
    `client/question-request` and `-result`, `client/answer-request` and `-result`;
  - changed: `tool/declaration.schema.json` (`shape`), `events/run-paused`, `events/run-ended` (a shaped output),
    `events/run-started` (a shaped input), `client/run`, `client/status-result`, `client/perform-update`,
    `config/flow`, error codes.

  The protocol's next release is a minor bump.
- `packages/troupe`:
  - tools: `core/tools/ask.json`, `ask.py`, the registry's shaped fields, and a question module;
  - the run aggregate and projections;
  - the flow decider (a module beside `flow_paused`);
  - an answer handler beside resume's;
  - config's `theatre` kind, its projection and checks;
  - status, logs, and the CLI's `question` and `answer` commands.
- `troupe-run/infrastructure`: `oob/troupe-spec-purposes.json` gains the `questions` spec's Purpose, in a pull request
  merged after this one.
- Out of scope: time limits (`question-timeouts`), an agent asking mid-step (`mid-step-ask`, which brings the actor
  layer), passing a question to another role (#148), gates moving onto questions, and terminal prompts.
