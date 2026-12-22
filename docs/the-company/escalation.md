---
title: Escalation
description: Questions, and the role that answers them.
status: written
prerelease: true
---

An escalation is how an agent gets a decision it can't make itself: it asks a question, mid-step, of the role that
owns the decision. A flow's `ask` step asks one between steps, and an agent offered `ask` asks one mid-step. Either
way, the performance waits for the answer.

## A question

A question is a [cue](../prompt-book/glossary.md) addressed to a role, carrying a brief:

- **a headline,** the question in one line;
- **a synopsis or detail, or both:** what the person answering needs to know, and items that support it, each text
  or a link to a URL, a path in the work, or the performance's own status or diff;
- **what an answer is:** yes or no, a choice of options (one, several, or your own words when the question allows
  it), a number, a date, a time, a duration, a zone or text, each with what it means, such as what choosing an option
  does;
- **a recommendation,** when there is one, and why. An agent's question always has one.

It goes to a role, never to "the human": any role the theatre [declares](../stagecraft/configure-roles.md), such as
`director` or `qa`, whether or not anyone holds it. Whoever holds the role picks it up. Anyone else may answer in
their place with `troupe answer --override`, recorded as an override
([Configure roles and people](../stagecraft/configure-roles.md#answer-for-a-role-you-dont-hold)). A role a
question names can't be removed until nothing names it, and renaming a role carries every `to` that names it. See
[Roles and actors](roles-and-actors.md).

## Asking between steps

A flow's `ask` step asks a question and waits for its answer ([build a flow](../stagecraft/build-a-flow.md#ask-a-question)
says how one is written). `troupe perform` stops there with exit 4, as it does at any wait, and says who it waits for:

```text
troupe: step confirm (ask): waiting for an answer from director.
```

- **`troupe status`** lists every open question first, before anything else, as
  `01JD6…  review  step confirm asks director: "Ship the writer's change to reviewers?"`.
- **`troupe question <performance>`** shows the question whole, with the command that answers it.
- **`troupe answer <performance> <value> --reason TEXT`** answers it. `--choice LABEL` picks an option (repeat it for
  several, when the question allows), `--other TEXT` gives your own words instead, and `--recommended` takes the
  recommendation. The reason is required. The answer is checked against what an answer is, and one it doesn't take
  is refused, naming what it does. Then the flow carries on in your terminal, and its next step is told the
  question, the answer, who gave it, in which role, and why.

A question is answered once, in the flow's home, by a holder of its role who runs troupe there, or by anyone else
with `--override`. `troupe discard <performance>` ends a
flow that asks instead. A recommendation is checked when the flow is set and again when the question is asked: one
that no longer fits, such as a date that has passed, fails the step.

## An agent asking mid-step

An actor that lists `ask` in its [tools](roles-and-actors.md) can ask a question in the middle of its step, when it
reaches a decision that isn't its own:

```yaml
tools: [ask]
```

Its agent calls `ask` with the brief: a headline, a synopsis or detail, what an answer is, and a recommendation with
its rationale. Say a writer finds the `--v1` flag nothing reads any more, and asks whether to keep it or drop it,
recommending drop because nobody passes it. Its run pauses, and `troupe perform` stops with exit 4:

```text
troupe: writer called ask: waiting for an answer from director.
```

The question, `troupe question` and `troupe answer` then work as for a flow's question: `troupe status` lists it
first, and `troupe question <performance>` shows it whole, `Asked by: writer, at step write of flow release`, for a
flow `release` of the one step `write`, and when.
Two days later ada runs `troupe answer <performance> drop --reason "nobody uses it"`. The same run carries on, with
the agent's whole conversation, and the call's result is the answer: `drop`, who gave it, in which role, and why.
The agent finishes its step, and the performance goes on. `troupe logs` shows the question and the answer among the
run's events.

- **A recommendation is required,** and it has to be an answer the question takes: one of its options, a number
  within its bounds, a date in its range. An agent that can't recommend anything hasn't done the research to ask.
- **A malformed question costs a turn, not the run.** One with no recommendation, an answer type troupe doesn't
  have, or a field it doesn't know gets an error result naming every problem at once, and the agent can fix it and
  ask again. Nothing is asked until a call is valid.
- **The role** is the call's `to` when it gives one, else the actor's `questions.to`, else the theatre's
  `questions.to`, else `director`. The `ask` tool's description lists the roles the theatre declares, each with its
  description, so the agent knows who each is for, and its `to` takes only those. A role that isn't declared is
  refused, as a malformed question, naming the roles that are.
- **A limit comes from config, never the call.** An agent can't give itself an answer by setting a short limit, so a
  call that sets `timeout` or `onTimeout` is an error result. The actor's `questions.timeout` and
  `questions.onTimeout` come first, then the theatre's, as below.
- An agent can ask as often as it needs, one question at a time, and its run's [time limit](performances-and-runs.md#a-runs-limits) counts only the time it
  was running. `troupe discard <performance>` ends it while it waits.

Asking mid-step needs a runner that can carry a conversation on, as `wait` does, and every runner troupe ships can:
`claude-code`, `ollama`, `openai`, `anthropic`, `mistralrs` and `scripted`. A `claude-code` actor that lists tools
needs Claude Code 2.1.296 or later ([Roles and actors](roles-and-actors.md)).

## When nobody answers in time

A question waits for its answer, however long that takes, unless config gives it a time limit. Only config can: an
agent can't give itself an answer by setting one.

- **`timeout`,** how long the question waits, as a duration such as `2d`, set on the ask step, on the actor for its
  agent's own questions, or for the whole theatre, the nearest first. A step's or an actor's `timeout: never` means
  no limit, even when the theatre sets one.
- **An ask step's deadline takes its `timeout` exit**, which the step's `next` routes, such as
  `next: {keep: land, throw-away: discard, timeout: discard}`. Unrouted, it ends the performance `timed-out`, with
  the work so far held. An ask step takes no `onTimeout`
  ([Build a flow](../stagecraft/build-a-flow.md#give-a-question-a-time-limit)).
- **An agent's question takes `onTimeout`,** the actor's `questions.onTimeout`, else the theatre's: what
  `troupe resume` does once the deadline has passed. `recommendation` takes the recommendation as the answer, and
  `fail` fails the step. Without a setting it's `fail`.

The question records its limit when it's asked: the deadline, and where each setting came from, with an agent's
question's `onTimeout`. Config changed later doesn't move it. `troupe status` ends the question's line with what
resume does then, such as `(until 09:00, then exits timeout to discard)` for an ask step, or
`(until 09:00, then takes the recommendation)` for an agent's question, and `(overdue since 09:00: …)` once it has
passed. `troupe question` shows the same.

Nothing happens at the deadline by itself. Someone runs `troupe resume <performance>`:

- **Before the deadline,** resume is refused, naming the deadline and `troupe answer`. `--now` doesn't cut a question
  short.
- **After it, at an ask step,** troupe records a `question.timed-out` notice, and the step ends `failed`, taking its
  `timeout` exit, which troupe chose. It goes on to the step `next` routes it to, or to `discard` or `stop`;
  unrouted, the performance ends `timed-out`, the work so far waits for `troupe accept` or `troupe discard`, and
  resume exits 1.
- **After it, at an agent's question with `recommendation`,** troupe records the recommendation as the answer, in its
  own name and with its reason (`no answer by 2026-12-07 09:00+11:00; took the recommendation`), and the agent
  carries on with it as its answer. A recommendation that no longer fits, such as a date that has since passed, isn't
  taken: the step fails as it would with `fail`.
- **After it, at an agent's question with `fail`,** troupe records a `question.timed-out` notice, and the agent's run
  ends there, exiting `timeout`, which goes where the step routes it, as an ask step's does.

`troupe resume <performance> --rehearse` says which it would do, and records nothing. An answer given after the
deadline still wins, until someone resumes. A limit that would take a recommendation the question doesn't have is
refused when the actor's or the theatre's setting is set.

## Research first

troupe defines no research steps. An agent's instructions, in its [character](../prompt-book/glossary.md) or a
step's direction, can tell it to research before it asks: check the issues, read the docs, look up the relevant
standard. A question then brings a brief, not a bare question.

## Not decided yet

Reaching the person who holds a question's role, rather than waiting for them to run troupe in the flow's home.
