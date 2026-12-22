---
title: "Flows: fork, join, swarm, loop"
description: How work branches.
status: written
prerelease: true
---

A flow is how work moves through your process. troupe is built toward work that branches: tasks fork, join, swarm
and loop, instead of one agent working in a line. A flow so far is steps that run one after another, each going on
by the exit it took: a review that approves lands the work, one that asks for changes goes on to a rewrite, and one
that rejects throws the work away.

## Steps and their exits

A flow in your config is a map of steps by id. Each actor's step names its *performer*, the actor that runs it, and
its `next`, where it goes when it's done, or a map of its exits and where each goes; `start` names the step the flow
starts at.
[Build a flow](../stagecraft/build-a-flow.md) shows how to write one. `troupe perform <flow>` runs its steps from
`start`, one after another, as one [performance](performances-and-runs.md), each step a run, and names each by its
id as it starts:

```text
troupe: performance 01JD6… (review, 3 steps) starting
troupe: step write: run 5e1f… starting; …
```

- **Each step takes an exit as it ends**, and the exit says where the flow goes: on to a step, or to one of the ends
  `land` (the work lands), `discard` (it's thrown away) or `stop` (the performance stops, its work held). A step's
  own exit is `done`, or the exits its `next` names, such as `approve`, `amend` and `reject`, among which its agent
  chooses with the Finish tool, and an ask's answer can be its exit. troupe takes `failed` (it failed, crashed or
  couldn't start) and `timeout` (its time ran out), which a step can route too; unrouted, they end the performance
  `failed` or `timed-out` with its work held ([When a flow stops](#when-a-flow-stops)). Each run records its exit with
  its end, as `Run.Exited`, with who chose it and why, and a run cancelled with Ctrl-C records none.
  [Build a flow](../stagecraft/build-a-flow.md#branch-on-an-exit) shows how to branch.

- **Each step builds on the work before it.** A step works in its own worktree, made from the work of the steps
  before it, so your files don't change while the flow runs. Its own changes are recorded apart from the flow's work
  so far, and the check of what it may change judges only its own.
- **Each step is told what came before.** It gets the direction you gave the flow, its own direction, the previous
  step's brief (how it ended, the files it changed, and what it said last), and one line for each earlier step. Each
  earlier step's brief, diff and log are in its worktree, under `.troupe/performance/`, never in a diff and with any
  credential masked, with its `step.json`: the same read-back for every kind of step.
- **A [gate](gates-and-decisions.md#between-a-flows-steps) sits after every actor's step, at its end, and follows the
  exit it took.** When the exit goes on to another step, troupe lets the work go on by itself, unless its actor's
  approvers put another role first: then the flow waits for that role's answer. When it lands, that step is the
  landing: its gate keeps the whole flow's work at once, as a single run's gate keeps its own, and the approval lists
  every step's exit on the path, then the gate's. When [tool steps](#tool-steps) follow it, its gate still runs at
  its end, and approving it keeps the work at the flow's end. A step that changes nothing, or that failed or timed
  out, reaches no gate, and an exit that goes to `discard` or `stop` reaches none either.
- **A step can set its own [run limits](performances-and-runs.md#a-runs-limits)**: its `timeout`, such as a longer
  one for a step that builds everything, and the rest with `runs`. They win over its actor's and the theatre's,
  limit by limit, and `troupe perform <flow> --timeout` wins over them all. A tool's step takes no `runs`: it starts
  no runner.
- **Every check runs over every step before anything runs.** A step whose actor is missing, whose runtime has no
  credential, or that policy refuses, refuses the whole flow, and nothing is recorded. `troupe perform <flow>
  --rehearse` shows every step as its run would start, a tool's step with what it would work out as it starts, and
  records, asks and calls nothing ([Rehearse a flow](../stagecraft/build-a-flow.md#rehearse-a-flow)).

## When a flow waits

A flow that waits at a step's gate stops with exit 4, as a single run does. `troupe diff <performance>` shows the
flow's work so far. Then:

- **`troupe approve <performance>`** lets the work go on and runs the rest of the flow in your terminal, as
  `perform` would, with config as it was when the flow started: an edit made while it waited doesn't change what it
  runs. `--rehearse` checks the remaining steps and runs nothing.
- **`troupe reject <performance>`** ends the flow `rejected` and removes its worktrees. Nothing reaches your files.

## Tool steps

A step can run a tool instead of an actor. troupe has four so far: `wait`, which waits for a duration,
`wait-until`, which waits until a time of day or a timestamp ([build a flow](../stagecraft/build-a-flow.md#wait-until-a-time)
says how each is written), `ask`, which asks a role a question ([below](#when-a-flow-asks)), and `wait-for`, which
waits for a pull request ([build a flow](../stagecraft/build-a-flow.md#wait-for-a-pull-request)). A tool's step
is a run with no runner and no worktree: it changes no files, reaches no gate, and passes the work before it on to
the next step unchanged. The next step is told what it did (`Step pause (wait) for 10m: succeeded.`), and its output
is in `.troupe/performance/2-pause/output.json`: each step's history folder is named for its place in the order the
steps ran and its id.

A wait that isn't due pauses the performance, and records the instant it's due, so it holds on whichever machine
carries it on. `troupe perform` stops there with exit 4, and says when it's due:

```text
troupe: step pause (wait): waiting until 14:32.
```

- **`troupe resume <performance>`** carries it on once it's due, running the rest of the flow in your terminal, as
  approve does, with config as it was when the flow started. Before then it's refused with `performance.not-due`,
  naming the time.
- **`troupe resume <performance> --now --reason TEXT`** cuts the wait short. The reason is required, and recorded
  with who resumed it.
- **`troupe discard <performance>`** ends a paused flow: it removes the work so far, ends the wait `cancelled`, and
  ends the performance `rejected`. `troupe approve`, `reject` and `accept` are refused while it's paused, naming
  resume and discard.

A flow can end with tool steps. The last actor's step is still the landing: troupe approves its work to be kept at
the flow's end (or a person does, when its actor's approvers put another role first), and keeps it when the last tool
step ends, without asking again. If your files changed meanwhile so that the work no longer applies, the gate passes to
the next approver, such as `director`, with a cue on the landing step's run, and resume exits 4:
`troupe approve <performance>` or `troupe reject <performance>` answers it.

An agent can wait too, in the middle of its own step, when its actor or step lists `wait`, `wait-until`, `ask` or
`wait-for` in its `tools`. The flow then waits with its run, and `troupe resume` carries the same run on with its
conversation ([Build a flow](../stagecraft/build-a-flow.md#let-an-actor-wait-mid-step)).

A `wait-for` step waits for a pull request outside troupe instead of a time, such as PR #12 merging. troupe asks its
[source](../stagecraft/sources.md) when the step starts and once on each `troupe resume`, never in the background:
resume carries the flow on once it sees it happen, and is refused, saying what it saw, until then
([Build a flow](../stagecraft/build-a-flow.md#wait-for-a-pull-request)).

Resume, like every answer, works only in the flow's home, and is refused while something else drives it.

## Inputs and references

A flow can declare inputs, each with a [type](../stagecraft/build-a-flow.md#inputs-and-references): `text`,
`number`, `duration`, `date`, `time`, `datetime`, `zone`, `yes-no` or `choice`. `troupe perform <flow> --input
<name>=<value>` gives each one, the performance's start records them typed, and every step is told them and can read
them in `.troupe/performance/inputs.json`. A tool step's input can name a flow input, `{input: delay}`, or an earlier
step's output, `{step: first, output: for}`, instead of a written value. troupe checks a reference when the flow is
set, so it names something that will be there and of a type that fits, and resolves it when its step starts, from
what was recorded. [Build a flow](../stagecraft/build-a-flow.md#inputs-and-references) shows how. An actor can
declare outputs too, which its agent sets with the Output tool, and a later step names them the same way
([An actor's outputs](../stagecraft/build-a-flow.md#an-actors-outputs)).

## When a flow asks

An `ask` step asks a role a [question](escalation.md) and waits for its answer. `troupe perform` stops there with
exit 4, and names the question and the commands that answer it:

```text
troupe: step confirm (ask): waiting for an answer from director.
```

- **`troupe question <performance>`** shows the question whole: what it's about, what an answer is, the
  recommendation, who it's for, and who asked and when.
- **`troupe answer <performance> <value> --reason TEXT`** answers it, and runs the rest of the flow in your terminal,
  as resume does, with config as it was when the flow started. The next step is told the question, what it asked
  for and recommended (`It asked for yes-no, recommending yes (the tests pass).`), and the answer, who gave it, in
  which role, and why (`Answered yes by ada@example.com, as director: looks fine.`), and the ask's
  `question.json` and `output.json` are in `.troupe/performance/1-confirm/`. `--rehearse` checks the answer and shows
  the steps that would run.
- **`troupe discard <performance>`** ends a flow that asks, as it ends a paused one. `troupe approve`, `reject` and
  `accept` are refused while it asks, naming answer and discard, and so is `troupe resume`, unless the question's
  time limit has passed (below).

A question goes to the step's `to`, else the theatre's `questions.to`, else `director`. A `to` names a role the
theatre declares, whether or not anyone holds it; one it doesn't declare is refused when the flow is set, naming the
roles it does.

A question can have a time limit, set in config on the step or the theatre
([build a flow](../stagecraft/build-a-flow.md#give-a-question-a-time-limit)). Before its deadline `troupe resume` is
still refused. After it, resume takes the recommendation as troupe's answer, or fails the step, as the limit says,
and an answer given after the deadline still wins until someone resumes
([escalation](escalation.md#when-nobody-answers-in-time)).

## When a flow stops

A step that fails or couldn't start, and routes no `failed`, stops the flow, and the performance ends `failed`; one
whose time ran out, routing no `timeout`, ends it `timed-out`; an exit that goes to `stop` ends it `stopped`; and a
step cancelled with Ctrl-C ends it `cancelled`. The flow's work so far waits, settled as a whole: `troupe accept <performance>` keeps it, and
`troupe discard <performance>` removes it. Naming one of its runs is refused with `performance.settled-whole`, since
each step builds on the ones before. `troupe perform` exits 1 when the flow didn't land its work, even if the step it
stopped at succeeded, and says why: `troupe status` shows such a line as
`stopped at step review (exit hold), its work held: troupe accept 3f2a9c1e or troupe discard 3f2a9c1e`. An exit
that goes to `discard` throws the work away there instead, as a reject does: the performance ends `rejected`, its
worktrees are removed, and `troupe perform` exits 1. If a step couldn't start, or `troupe perform` stopped partway through one, the work so far is
the earlier steps', and accept and discard settle that. While a flow is being performed, even between two steps,
`troupe status` shows it running, and approve, reject, accept, discard and diff are refused with
`performance.running`, pointing you to `troupe logs <performance> --follow`. A flow stopped between two steps has no
step waiting, so `troupe approve` and `troupe reject` point you to accept or discard. Every refusal names only commands
that would work then: the performance, not one of its runs, and only discard when there's nothing to keep.

Once a step's work goes on, its worktree is removed. If that fails (a file still open, on Windows), troupe says so
with `workspace.not-removed` and carries on, since the work is already in the next step. Whatever ends the flow (its
last gate, a reject, accept or discard) tries again to remove every worktree the flow made, and names any it can't.

## Where a flow is answered

A flow is answered and settled only in its home: the clone or worktree that performed it, where its first step ran.
Its diffs and worktrees are there, in `.troupe/local`, which is never committed. In another clone that has pulled its
events, approve, reject, accept, discard and diff are refused with `performance.elsewhere`. `troupe status` still
shows it there, as `unfinished elsewhere` while it's open.

If its home is gone (deleted, or its `.troupe/local` cleared), nothing needs doing: troupe behaves as if it never
existed. Where some of its events had already reached another clone, `troupe status` there goes on showing it as
`unfinished elsewhere`; it blocks nothing. Clearing such a line is a known gap,
[#571](https://github.com/troupe-run/troupe/issues/571). Answering a flow from another clone is planned
([#12](https://github.com/troupe-run/troupe/issues/12)).

If you carry a flow on along two branches (reject it on one and approve it on the other, say, or approve it on both)
and then merge them, its history isn't one line any more: it's **split**. troupe picks none of what the branches
left. `troupe status` says what each left, such as
`split across branches: rejected on one; step review waiting on two`, in its line and in a `performance.split`
notice, and lists none of its cues. A run that was itself answered differently on each branch shows its changes as
`forked`, listing what each branch did with it, on which branch and when, with a `run.forked` notice. `approve`,
`reject` and `accept` are refused. `troupe diff <run>` shows any one run's work. `troupe discard <performance>`
discards everything the branches left, ending the flow `rejected` if nothing had ended it. Your files hold
whatever your merge kept.

## Reading a flow back

- **`troupe status`** lists a flow as one line, saying where it is by its step's id (`waiting at step review`,
  `failed at step test`, `timed-out at step confirm (exit timeout)`, `completed`, or, paused, `step pause (wait): waiting until 14:32` and then `due since
  14:32`, with the date when it isn't today, or `step confirm (ask): waiting for an answer from director`), with its
  runs under it. Every open question
  is listed first, before anything else, with who holds its role, and the ones for roles you hold before the rest.
  `troupe status <performance>` shows every step, with the exit its run took, why, and where it went, such as
  `exit: amend ("the tests are thin") on to rewrite`.
- **`troupe logs <performance>`** shows every step's log in order, each headed by its step, and a tool's step's
  pause and resume: who resumed it, and why when it was cut short, or the question it asked and the answer, who gave
  it, in which role and why. With `--follow`, it goes on from step to step
  until the flow ends or waits.
- **`troupe diff <performance>`** shows the flow's work so far as one diff.

## Not decided yet

Forking and joining ([#145](https://github.com/troupe-run/troupe/issues/145)), looping
([#146](https://github.com/troupe-run/troupe/issues/146)) and swarming
([#147](https://github.com/troupe-run/troupe/issues/147)) come later, and each decides then what it means.
