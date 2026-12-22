---
title: Gates and decisions
description: Where work waits for a person.
status: written
prerelease: true
---

A **gate** is a point where work waits for a decision from whoever owns it. Every run that works in its own
worktree and succeeds with changes passes one when it ends: its actor's **approvers** say who may let its work
through. A [flow](flows.md) has one after each step ([Between a flow's steps](#between-a-flows-steps)). A gate can
go to any role the theatre [declares](../stagecraft/configure-roles.md).

## Who approves

An actor lists its approvers in order, in its config:

```yaml
approvers: [troupe, director]
```

- **`troupe`** is troupe itself. It approves a run whose changes apply cleanly to your files, and keeps them: so by
  default, work lands without anyone having to accept it. When the changes conflict with what you've changed since,
  it can't act, and passes the gate to the next approver.
- **Any other role** is one the theatre declares: the built-in `director`, or one of your own, such as `qa`.
  Its holders answer for it, and anyone else only with `--override`, recorded as an override. When the gate
  reaches it, the run waits for that role's answer. A role nobody holds can be named too: roles say whom to ask.

An actor that sets no approvers gets `troupe`, then `director`. `approvers: [director]` makes every run wait for you,
as the [first run](../opening-night/first-performance.md)'s example actors do, and `approvers: [troupe, qa]` keeps
clean work by itself and sends a conflict to `qa`. A list must end with a role other than `troupe`, so work troupe
can't keep is always cued to a role, `troupe` can come only first, and each role is named once. An actor that works
in the theatre (`workspace: theatre`) has no gate: its work lands as it's made.

For now a list names only one role other than `troupe`: `[troupe, qa, director]` is refused, since a role that's been
cued can't pass the gate on yet. That waits for approvals that can time out
([#839](https://github.com/troupe-run/troupe/issues/839)). A role that isn't declared is refused, naming the roles
there are, and so is removing a role an approvers list names. Renaming a role
(`troupe config mv roles.qa roles.quality`) renames it in every approvers list too.

Only a run that succeeded with changes reaches its gate. A run that failed or was cancelled leaves its changes for
you to `troupe accept` or `troupe discard`, as before.

## When a run waits for you

A gate that reaches a role other than `troupe` raises a **cue**: an open request to that role, with a brief. It says
whose run it was, how it ended, what it changed, and why it came to the role, such as the files that conflict.
("Cue" is a provisional name.)

- `troupe perform` says the run succeeded and its work waits, and exits 4: waiting, not failure.
- `troupe status` lists every open cue above the runs, with the role each is for.
- `troupe diff <run>` shows the changes. `troupe approve <run>` keeps them, and `troupe reject <run>` throws them
  away. Both take `--reason`, `--rehearse` and `--override`. While a cue is open, `troupe accept` and
  `troupe discard` are refused, so nothing gets round the gate.

## Between a flow's steps

A flow's step has no approvers of its own: its gate tries its actor's approvers, or troupe's default, and
`troupe status <run>` says which (`actor` or `default`). A step that sets `approvers` is refused, with the command
that sets them on its actor.

A step's gate follows the exit its run took, not the step's place in the flow:

- **An exit that goes on to another step:** approving means the work goes on to that step, not to your files: troupe
  approves at once, so a flow runs unattended, unless its actor's approvers put another role first, such as
  `director`. Then the flow waits, its cue saying approving lets the work go on to that step, and
  `troupe approve <performance>` lets it go on and runs the rest of the flow in your terminal, with config as it was
  when the flow started. `troupe reject <performance>` ends the flow and removes its worktree.
- **An exit that lands:** the step's gate keeps the whole flow's work at once, as a single run's gate keeps its own,
  and its cue says approving keeps the work. It's reached whenever the flow has changes, even if the step made none
  itself.
- **A step that changes nothing** reaches no gate, and the next step starts. Nor does a step that failed or timed
  out, or one whose exit goes to `discard` or `stop`.

So the same step can do both: a review whose `approve` lands the work and whose `amend` goes on to a rewrite keeps
the work after `approve`, and lets it go on after `amend`.

Each approval between steps is recorded as `Run.ChangesApproved`, with the approval in its lineage.

## The answer is recorded

Every answer is recorded with its [lineage](lineage.md): who answered, in which role, why, and when. The event that
keeps a run's work carries the approval in its `approvals`: troupe's own, in role `troupe`, or a person's, in the role
the cue was for, such as `director` or `qa`. `troupe status <run>` shows a run's approvers and each step at its
gate.

## Decisions go to roles

- **A gate is addressed to a role,** never to "the human" or to a particular person. Whoever holds the role, a
  person or an agent, picks it up. So when someone else takes the role over, decisions follow them without your
  process changing. See [Roles and actors](roles-and-actors.md).
- **A role's holders answer its cues, and anyone else may by saying so.** `troupe approve` and `troupe reject` for
  a role you don't hold are refused, naming who holds it, unless you add `--override`; the answer is then recorded
  as an override, in the role the cue was for, with `holder: false`. With no people listed, whoever runs troupe
  holds `director`. Roles route work and record who acted, not who may act
  ([Configure roles and people](../stagecraft/configure-roles.md#answer-for-a-role-you-dont-hold)). An agent can't
  answer a cue yet.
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
