---
title: Escalation
description: Questions, and the role that answers them.
status: written
prerelease: true
---

An escalation is how an agent gets a decision it can't make itself: it asks a question, mid-step, of the role that
owns the decision. troupe builds the question first: a flow's `ask` step asks one between steps, and the flow waits
for the answer. An agent asking mid-step isn't built yet.

## A question

A question is a [cue](../prompt-book/glossary.md) addressed to a role, carrying a brief:

- **a headline,** the question in one line;
- **a synopsis or detail, or both:** what the person answering needs to know, and items that support it, each text
  or a link to a URL, a path in the work, or the performance's own status or diff;
- **what an answer is:** yes or no, a choice of options (one, several, or your own words when the question allows
  it), a number, a date, a time, a duration, a zone or text, each with what it means, such as what choosing an option
  does;
- **a recommendation,** when there is one, and why.

It goes to a role, never to "the human". Whoever holds the role picks it up. Until roles config says who holds which
role, troupe has one role a question can go to, `director`, held by whoever runs troupe. See
[Roles and actors](roles-and-actors.md).

## Asking between steps

A flow's `ask` step asks a question and waits for its answer ([build a flow](../stagecraft/build-a-flow.md#ask-a-question)
says how one is written). `troupe perform` stops there with exit 4, as it does at a gate, and says who it waits for:

```text
troupe: step 1/2 ask: waiting for an answer from director.
```

- **`troupe status`** lists every open question first, before anything else, as
  `01JD6…  review  step 1/2 asks director: "Ship the writer's change to reviewers?"`.
- **`troupe question <performance>`** shows the question whole, with the command that answers it.
- **`troupe answer <performance> <value> --reason TEXT`** answers it. `--choice LABEL` picks an option (repeat it for
  several, when the question allows), `--other TEXT` gives your own words instead, and `--recommended` takes the
  recommendation. The reason is required. The answer is checked against what an answer is, and one it doesn't take
  is refused, naming what it does. Then the flow carries on in your terminal, and its next step is told the
  question, the answer, who gave it, in which role, and why.

A question is answered once, in the flow's home, and only by a person while `director` is the only role. `troupe
discard <performance>` ends a flow that asks instead. A recommendation is checked when the flow is set and again
when the question is asked: one that no longer fits, such as a date that has passed, fails the step.

## When nobody answers in time

A question waits for its answer, however long that takes, unless config gives it a time limit. Only config can: an
agent can't give itself an answer by setting one. The limit has two settings, each set on the ask step or for the
whole theatre, and each resolved on its own, the step's first:

- **`timeout`,** how long the question waits, as a duration such as `2d`. A step's `timeout: never` means no limit,
  even when the theatre sets one.
- **`onTimeout`,** what `troupe resume` does once the deadline has passed: `recommendation` takes the recommendation
  as the answer, and `fail` fails the step. Without a setting it's `fail`.

The question records its limit when it's asked: the deadline, what happens then, and where each setting came from.
Config changed later doesn't move it. `troupe status` ends the question's line with
`(until 09:00, then takes the recommendation)`, or `(overdue since 09:00: resume fails the step)` once it has
passed, and `troupe question` shows the same.

Nothing happens at the deadline by itself. Someone runs `troupe resume <performance>`:

- **Before the deadline,** resume is refused, naming the deadline and `troupe answer`. `--now` doesn't cut a question
  short.
- **After it, with `recommendation`,** troupe records the recommendation as the answer, in its own name and with its
  reason (`no answer by 2026-12-07 09:00+11:00; took the recommendation`), and the flow carries on. The next step is
  told troupe answered. A recommendation that no longer fits, such as a date that has since passed, isn't taken: the
  step fails as it would with `fail`.
- **After it, with `fail`,** troupe records a `question.timed-out` notice, the step and the performance fail, and
  resume exits 1. The work so far waits for `troupe accept` or `troupe discard`, as after any failed step.

An answer given after the deadline still wins, until someone resumes. A limit that would take a recommendation the
question doesn't have is refused when the flow or the theatre's setting is set.

## Research first

troupe defines no research steps. An agent's instructions, in its [character](../prompt-book/glossary.md) or a
step's direction, can tell it to research before it asks: check the issues, read the docs, look up the relevant
standard. A question then brings a brief, not a bare question.

## Not decided yet

An agent asking mid-step, rather than a flow asking between steps, is open in
[#126](https://github.com/troupe-run/troupe/issues/126). Reaching the role that owns the decision, rather than
whoever runs troupe, comes with roles, in [#148](https://github.com/troupe-run/troupe/issues/148).
