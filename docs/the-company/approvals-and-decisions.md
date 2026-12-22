---
title: Approvals and decisions
description: Where work waits for a person.
status: written
prerelease: true
---

Work waits for a decision only where your process says so. An **approval** is a [flow](flows.md)'s step like any
other: its exits are its outcomes, and the one its performer picks says where the work goes next. When a flow ends,
troupe's **landing check** puts the whole of its work into your files, all or nothing, and records whether it went
in cleanly. There's nothing else: no hidden wait after a run, and no list of approvers on an actor.

## An approval is a step

A step that approves is written like any step, with an exit for each outcome. The [first
run](../opening-night/first-performance.md)'s flow ends with one, an `ask` step for `director`:

```yaml
start: lead
steps:
  lead: {performer: lead, next: reviewer}
  reviewer: {performer: reviewer, next: approve}
  approve:
    tool: ask
    with:
      to: director
      headline: Keep the flow's work?
      detail: [{ref: diff}]
      answer:
        type: choice
        options:
          - {label: keep, consequence: applied to your files, unstaged}
          - {label: throw-away, consequence: worktrees removed, your files unchanged}
    next: {keep: land, throw-away: discard}
```

- **The answer is the exit.** `keep` routes to `land`, a built-in end: the flow ends and its work lands, through the
  landing check. `throw-away` routes to `discard`, another: the flow ends `rejected`, its worktrees are removed, and
  your files don't change.
- **An exit can route to a step instead,** such as `amend: write`, sending the work back with the reviewer's
  comments. An agent can approve too: a step whose performer is an agent finishes by choosing one of its exits.
- **Where you put the step is up to you.** Before the last actor's step, it lets work go on only once someone says
  so. At the end, it's how you see the work before any of it is yours. With no approval step at all, a flow's work
  lands as soon as it ends, when it applies cleanly.

`troupe perform` stops at the step with exit 4: waiting, not failure. `troupe diff <performance>` shows the work so
far, and `troupe answer <performance> keep` answers it. `troupe approve` and `troupe reject` went in 0.8.0: they're
refused with `cli.removed`, naming `troupe answer`, `troupe accept` and `troupe discard`. An actor's `approvers` are
refused too, with a fix that says to write a flow whose step approves.

## The landing check

When a flow ends by landing (a step with no `next`, or an exit routed to `land`), troupe applies the whole of its
work to your files, unstaged, all or nothing. Between steps there's nothing to check: each step is built on the work
so far, in its own worktree.

- **Clean:** the work is in your files, `git diff` shows it like any change of your own, the flow's worktrees are
  gone, and the performance ends `completed`. troupe records the landing as its own: `troupe: clean`.
- **Conflict:** you've changed the same lines since, so the work doesn't apply. troupe changes no file, keeps the
  worktrees, and records `Run.LandingConflicted` with the files. The performance waits for `director`, and
  `troupe perform` exits 4:

```text
troupe: performance 01JD6…: the landing conflicts in NOTES.md: troupe accept 01JD6… once it applies, or troupe discard 01JD6…
```

`troupe status` lists it first, as `review  waiting for director: the landing conflicts in NOTES.md`, with the same
fix. Restore or commit your side of `NOTES.md` and `troupe accept <performance>` lands the work, or `troupe discard
<performance>` throws it away. Anyone may settle it, with no `--override`: troupe records who did, in the role
`director`, and whether they hold it. An accept that still conflicts is refused with `run.changes-conflict`, naming
the files, and the conflict stays open.

A flow that ends any other way, at `discard`, at `stop`, or on a failed step, never reaches the landing check. A flow
that stops part-way holds its work so far, settled whole with `troupe accept <performance>` or `troupe discard
<performance>` ([When a flow stops](flows.md#when-a-flow-stops)).

## The decision is recorded

Every exit is recorded with its [lineage](lineage.md): who chose it, in which role, whether they hold that role, and
why. The event that lands the work lists every exit chosen on its path, then troupe's landing outcome as troupe's own:

```text
approve#1 keep (ada, director, holder)   troupe: clean
```

After a conflict that a person settled, troupe's entry reads `troupe: conflict (NOTES.md)`, and the acceptance names
the person who settled it. No other event carries approvals. `troupe status <performance>` shows them.

## Decisions go to roles

- **An approval is addressed to a role,** never to "the human" or to a particular person. Whoever holds the role, a
  person or an agent, picks it up. So when someone else takes the role over, decisions follow them without your
  process changing. See [Roles and actors](roles-and-actors.md).
- **A role's holders answer its questions, and anyone else may by saying so.** `troupe answer` for a role you don't
  hold is refused, naming who holds it, unless you add `--override`; the answer is then recorded as an override, with
  `holder: false`. With no people listed, whoever runs troupe holds `director`
  ([Configure roles and people](../stagecraft/configure-roles.md#answer-for-a-role-you-dont-hold)).
- **A [question](escalation.md) can come mid-step too,** from an agent that reaches a decision that isn't its own.
  `troupe status` lists it above the runs, and `troupe answer` answers it.

## Nobody has to be watching

The [house](the-house.md) will run whether or not anyone's at a terminal, so a question or a landing conflict can
reach whoever owns it as soon as it's raised, not when someone happens to look. Until then, you find them with
`troupe status`.

## Across computers

The person who owns a decision may be working on another computer, with their own copy of the theatre. Nothing
about approvals may only work for one person on one computer. How a question reaches them and how their answer comes
back, whether through git or another transport, isn't decided yet: it's open in
[#12](https://github.com/troupe-run/troupe/issues/12).
