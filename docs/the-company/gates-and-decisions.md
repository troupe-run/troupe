---
title: Gates and decisions
description: Where work waits for a person.
status: written
prerelease: true
---

A **gate** is a point where work waits for a decision from whoever owns it. Every run that works in its own
worktree and succeeds with changes passes one when it ends: its actor's **approvers** say who may let its work
through. A [flow](flows.md) has one after each step ([Between a flow's steps](#between-a-flows-steps)). Gates
addressed to roles you define come later ([#148](https://github.com/troupe-run/troupe/issues/148)).

## Who approves

An actor lists its approvers in order, in its config:

```yaml
approvers: [troupe, director]
```

- **`troupe`** is troupe itself. It approves a run whose changes apply cleanly to your files, and keeps them: so by
  default, work lands without anyone having to accept it. When the changes conflict with what you've changed since,
  it can't act, and passes the gate to the next approver.
- **`director`** can be answered by any person who runs troupe in the theatre, whether or not config lists them as
  holding it. When the gate reaches it, the run waits for you.

An actor that sets no approvers gets `troupe`, then `director`. `approvers: [director]` makes every run wait for you,
as the [first run](../opening-night/first-performance.md)'s example actors do. A list must end with `director`,
so work never waits with nobody asked, and `troupe` can come only first. An actor that works in the theatre
(`workspace: theatre`) has no gate: its work lands as it's made.

Only a run that succeeded with changes reaches its gate. A run that failed or was cancelled leaves its changes for
you to `troupe accept` or `troupe discard`, as before.

## When a run waits for you

A gate that reaches `director` raises a **cue**: an open request to a role, with a brief. It says whose run it was,
how it ended, what it changed, and why it came to you, such as the files that conflict. ("Cue" is a provisional
name.)

- `troupe perform` says the run succeeded and its work waits, and exits 4: waiting, not failure.
- `troupe status` lists every open cue above the runs.
- `troupe diff <run>` shows the changes. `troupe approve <run>` keeps them, and `troupe reject <run>` throws them
  away. Both take `--reason` and `--rehearse`. While a cue is open, `troupe accept` and `troupe discard` are refused,
  so nothing gets round the gate.

## Between a flow's steps

A flow's step can set its own approvers, written as an actor's are. Without them it uses its actor's approvers, or
troupe's default, and `troupe status <run>` says which (`step`, `actor` or `default`).

- **Before the last step,** approving means the work goes on to the next step, not to your files: troupe approves
  at once, so a flow runs unattended, unless the step's approvers put `director` first. Then the flow waits, and
  `troupe approve <performance>` lets the work go on and runs the rest of the flow in your terminal, with config as
  it was when the flow started. `troupe reject <performance>` ends the flow and removes its worktree.
- **A step that changes nothing** reaches no gate, and the next step starts.
- **The last step's gate** keeps the whole flow's work at once, as a single run's gate keeps its own. It's reached
  whenever the flow has changes, even if the last step made none itself.

Each approval between steps is recorded as `Run.ChangesApproved`, with the approval in its lineage.

## The answer is recorded

Every answer is recorded with its [lineage](lineage.md): who answered, in which role, why, and when. The event that
keeps a run's work carries the approval in its `approvals`: troupe's own, in role `troupe`, or a person's, in role
`director`. `troupe status <run>` shows a run's approvers and each step at its gate.

## Decisions go to roles

- **A gate is addressed to a role,** never to "the human" or to a particular person. Whoever holds the role, a
  person or an agent, picks it up. So when someone else takes the role over, decisions follow them without your
  process changing. See [Roles and actors](roles-and-actors.md).
- **Until approvers can name a declared role, `director` is the only role a person answers in,** and any person who
  runs troupe in the theatre can answer for it, whether or not config lists them as holding it. An agent can't answer
  a cue yet. A theatre can already [declare roles of its own and say who holds each](../stagecraft/configure-roles.md),
  and gates will name them ([#846](https://github.com/troupe-run/troupe/issues/846)).
- **A [question](escalation.md) is a cue too,** addressed to a role in the same way: a flow's `ask` step asks one,
  and so does an agent mid-step, when it reaches a decision that isn't its own. `troupe status` lists it above the
  runs, and `troupe answer` answers it.

## Nobody has to be watching

The [house](the-house.md) will run whether or not anyone's at a terminal, so a cue can reach whoever owns it as soon
as it's raised, not when someone happens to look. Until then, you find cues with `troupe status`.

## Across computers

The person who owns a decision may be working on another computer, with their own copy of the theatre. Nothing
about gates may only work for one person on one computer. How a cue reaches them and how their answer comes back,
whether through git or another transport, isn't decided yet: it's open in
[#12](https://github.com/troupe-run/troupe/issues/12).
