# performances Specification

## Purpose

Capability: `cap:runs`, `cap:lineage`

Records every perform as a performance: one run of your process, with its own id, its start and its end, whose
steps are runs, so that whatever a perform caused can be found from the performance, and a performance id is taken
wherever a run id is.

## Requirements

### Requirement: Every perform records a performance
Every `perform` that starts a run SHALL record a performance around it. The performance SHALL be its own stream,
identified by a new UUID in canonical lowercase form minted by `perform`. Performing an actor SHALL record a
performance of one step, whose run is the actor's run. A refused or rehearsed `perform` SHALL record no performance.

#### Scenario: Performing an actor
- **WHEN** a person performs the actor `tester`
- **THEN** one performance is recorded, with one step whose actor is `tester`, and the run `perform` started is that
  step's run

#### Scenario: A refused perform
- **WHEN** a person performs an actor that policy refuses
- **THEN** no performance and no run is recorded

#### Scenario: A rehearsed perform
- **WHEN** a person performs an actor with `--rehearse`
- **THEN** no performance and no run is recorded

### Requirement: A performance's start is recorded with its first run's start
A performance's start SHALL be recorded in the same batch as its first run's start, so that neither is ever recorded
without the other. It SHALL hold what was performed (`actor` or `flow`, and its name), its `start`, its steps by id
(each one's performer or tool, its exits and their routes, and a worktree actor step's approvers with their source,
`actor` or `default`), the direction's reference, the config version, and its typed inputs, empty when it has none.

#### Scenario: The start of an actor's performance
- **WHEN** a person performs `tester`, which sets no approvers and works in a worktree, with direction `fix the tests`
- **THEN** the performance's start says an actor named `tester` was performed, with `start: tester` and one step
  `tester` whose performer is `tester`, whose `done` lands, and whose approvers are `troupe, director` from the
  `default`
- **AND** its direction reference is the run's direction reference, and its config version is the run's

#### Scenario: The start of a flow's performance
- **WHEN** a person performs the flow `review` (`write` by writer, then `review` by reviewer, whose actor sets
  `approvers: [director]`)
- **THEN** the performance's start says a flow named `review` was performed, with `start: write`, the step `write`
  whose `done` goes on to `review` and whose approvers come from `default`, and the step `review` whose `done` lands
  and whose approvers are `director` from `actor`; each step's `failed` ends the performance `failed` and its
  `timeout` ends it `timed-out`

#### Scenario: A start that can't be recorded
- **WHEN** a performance's batch can't be written because the config version it names is gone
- **THEN** neither the performance's start nor the run's start is recorded, and no worktree is made

#### Scenario: The start of a flow's performance with inputs
- **WHEN** a person performs the flow `release`, which declares `pr`, a number, with `--input pr=12`
- **THEN** the performance's start holds the input `pr` as the number 12, typed

#### Scenario: An actor's performance has no inputs
- **WHEN** a person performs `tester`
- **THEN** the performance's start holds empty inputs

### Requirement: A run's start names its step
A run's start SHALL name its step by the step's id, and its `seq`, its place in the order its performance's runs
started, counting from 1. A run after the first SHALL also name the run before it and the exit that run took, which
routed to this step. A one-actor perform's step SHALL be named for its actor.

#### Scenario: An actor's run
- **WHEN** a person performs `tester`
- **THEN** the run's start names the step `tester` and seq 1, names no run before it, and the run's lineage names the
  performance

#### Scenario: A flow's second run
- **WHEN** the flow `review` (`write`, then `review`) reaches `review`
- **THEN** reviewer's run start names the step `review`, seq 2, and writer's run with exit `done` as where it came
  from, and its lineage names the same performance as writer's

#### Scenario: A run after a named exit
- **WHEN** `review`'s run exits `amend`, routed to `rewrite`
- **THEN** `rewrite`'s run start names seq 3, and `review`'s run with exit `amend` as where it came from

### Requirement: A performance ends once nothing more will happen in it
A performance's end SHALL be recorded once nothing more will happen in it, with its outcome: `completed` (it landed),
`failed` (a step exited `failed` unrouted, or its changes couldn't be captured), `timed-out` (a step exited `timeout`
unrouted), `stopped` (an exit routed to `stop`), `rejected` (its work was turned down or discarded) or `cancelled`
(a step was cancelled). Work waiting at a gate, or a `perform` stopped without an end, SHALL have no end until a
person settles its run.

#### Scenario: A run that succeeds without changes
- **WHEN** a person performs an actor whose run succeeds and changes nothing
- **THEN** the performance ends `completed`, in the same batch as the run's end

#### Scenario: Work troupe keeps
- **WHEN** a worktree run succeeds with changes that troupe keeps at its gate
- **THEN** the performance ends `completed`, in the same batch as the acceptance

#### Scenario: A failed run
- **WHEN** a person performs an actor whose run fails
- **THEN** the performance ends `failed`, in the same batch as the run's end, and the run's changes still wait for
  accept or discard

#### Scenario: A run whose changes couldn't be captured
- **WHEN** a worktree run succeeds and capturing its changes fails, so they're `uncaptured`
- **THEN** the performance ends `failed`, in the same batch as the run's end, since its work can never reach its gate

#### Scenario: A cancelled run
- **WHEN** a person presses Ctrl-C during a run
- **THEN** the performance ends `cancelled`, in the same batch as the run's end

#### Scenario: Work waiting at a gate
- **WHEN** a run's work waits at its gate with a cue open to `director`
- **THEN** the performance has no end

#### Scenario: An exit to discard
- **WHEN** a step's run exits `reject`, routed to `discard`
- **THEN** the performance ends `rejected`, in the same batch as the run's end, and its worktrees are removed

### Requirement: Answering a gate ends a waiting performance
When a person approves a cue, the performance SHALL end `completed` in the same batch as the acceptance. When a
person rejects one, it SHALL end `rejected` in the same batch as the rejection.

#### Scenario: Approving
- **WHEN** a person runs `troupe approve <run>` on a run waiting at its gate
- **THEN** the run's acceptance and the performance's end, `completed`, are recorded together

#### Scenario: Rejecting
- **WHEN** a person runs `troupe reject <run>` on a run waiting at its gate
- **THEN** the run's rejection and the performance's end, `rejected`, are recorded together

#### Scenario: Accepting a failed run's changes
- **WHEN** a person accepts the changes of a run that failed
- **THEN** the acceptance is recorded, and the performance, which ended `failed` with the run, records nothing more

### Requirement: A performance's end is recorded once
A performance SHALL have at most one end, and nothing SHALL be recorded in its stream after it. A second end SHALL be
refused as a fault, and nothing SHALL be written for it.

#### Scenario: A second end
- **WHEN** an end is recorded for a performance that has ended
- **THEN** recording fails with `performance.out-of-sequence`, and nothing is written

### Requirement: A run is listed and summarised with its performance
`status` SHALL list one line per performance. A performance of one step SHALL be listed as its run, naming the
performance; a flow's line SHALL show its name and progress (the running, waiting or failed step, by its id, or its
end), with each of its runs on its own indented line. Every run summary SHALL name the run's performance and its step.

#### Scenario: Status names the performance and step
- **WHEN** a person runs `status <run>` for a run started by `troupe perform tester`
- **THEN** its summary names the performance `perform` printed, and the step `tester`

#### Scenario: Perform's result names the performance
- **WHEN** a person performs `tester` and its run ends
- **THEN** the run summary in perform's result names the performance and the step `tester`

#### Scenario: A flow waiting at a step
- **WHEN** the flow `review` waits after its step `write` and a person runs `troupe status`
- **THEN** one line names the performance, `review` and `waiting at step write`, and writer's run is listed under it

### Requirement: The CLI shows a performance before its run
`troupe perform`'s standard output on success SHALL name the performance, then the run, then `succeeded`. Each line of
`troupe status`'s list SHALL start with the performance's id, and `troupe status <run>` SHALL show the run's
performance and its step.

#### Scenario: A successful run
- **WHEN** a person performs `tester` and its run ends `succeeded`
- **THEN** standard output is one line naming the performance, the run and `succeeded`

#### Scenario: The list starts each line with the performance
- **WHEN** a person has performed `tester` and runs `troupe status`
- **THEN** the line for that perform starts with the performance's id, then names the run and its state as before

#### Scenario: A run's summary names its performance
- **WHEN** a person runs `troupe status <run>`
- **THEN** the summary shows the run's performance and its step

### Requirement: Settling a run ends a performance its perform left open
When a person's `accept` or `discard` settles a run whose performance has no end, the performance SHALL end in the
same batch: `completed` for an accept, `rejected` for a discard. This covers a perform that stopped after its run's
end and before troupe's turn at the gate, or before the run's end. A performance that has ended SHALL record nothing
more.

#### Scenario: Accepting after perform stopped before troupe's turn
- **WHEN** a run succeeds with changes, its perform stops before troupe's turn at the gate, and a person runs
  `troupe accept <run>`
- **THEN** the acceptance and the performance's end, `completed`, are recorded together

#### Scenario: Discarding an interrupted run
- **WHEN** a person runs `troupe discard <run>` for a run whose perform stopped without recording its end
- **THEN** the discard and the performance's end, `rejected`, are recorded together

### Requirement: A performance id is taken wherever a run id is
Wherever a command or query takes a run, it SHALL also take a performance's full id, or a prefix of at least 8 hex
digits matching exactly one run or performance. `approve` and `reject` SHALL act on the performance's step waiting at a
gate, refused with `gate.no-cue` when none waits, or `run.changes-settled` when its run or work was settled or let go on.
`accept`, `discard` and `diff` SHALL act on its work as a whole; `status` and `logs` SHALL show it and every step.

#### Scenario: Approving through the performance
- **WHEN** a flow's step 2 waits at its gate and a person runs `troupe approve <performance>`
- **THEN** step 2's run is approved

#### Scenario: Diffing a flow's work so far
- **WHEN** a flow failed at step 3 after steps 1 and 2 changed files, and a person runs `troupe diff <performance>`
- **THEN** it shows steps 1 to 3's changes as one diff against the performance's base

#### Scenario: Diffing through an actor's performance
- **WHEN** a person runs `troupe diff <performance>` for a worktree run's performance
- **THEN** it shows the run's diff

#### Scenario: A prefix that matches a run and a performance
- **WHEN** a run's id and another performance's id both start with `1a2b3c4d`, and a person asks for
  `status 1a2b3c4d`
- **THEN** it is refused with `run.ambiguous-id`, listing the run and the performance

### Requirement: Naming one run of a flow's work refuses settling it alone
`accept` and `discard` given a run of a performance of more than one step SHALL be refused with
`performance.settled-whole`, naming the performance to settle instead, since each step builds on the ones before.

#### Scenario: Discarding one step
- **WHEN** a two-step performance failed at step 2, and a person runs `troupe discard <step 1's run>`
- **THEN** it is refused with `performance.settled-whole`, naming the performance, and nothing is removed

### Requirement: Perform's exit code follows the performance's outcome
`troupe perform`, and `troupe approve` carrying a flow on, SHALL exit 0 when the performance ended `completed` or the
last run `succeeded` with nothing waiting at a gate and nothing else to do, 4 when its work waits at a gate or a
question, 130 when `cancelled`, and 1 otherwise, including when the performance ended `failed`, `timed-out`,
`stopped` or `rejected`, saying why on standard output. A `perform` refused before the run starts SHALL exit with
its error's code.

#### Scenario: Cancelled with Ctrl-C
- **WHEN** a person cancels a run with Ctrl-C
- **THEN** `troupe perform` exits 130, on Linux, macOS and Windows

#### Scenario: A crashed run
- **WHEN** a run ends `crashed`
- **THEN** `troupe perform` exits 1

#### Scenario: Waiting at a gate
- **WHEN** a run of an actor with approvers `[director]` ends `succeeded` with changes
- **THEN** `troupe perform` exits 4, and the exit-code table names 4 as waiting at a gate

#### Scenario: Kept at the gate
- **WHEN** a run with the default approvers ends `succeeded` and `troupe` keeps its changes
- **THEN** `troupe perform` exits 0

#### Scenario: A run that succeeded in a performance that failed
- **WHEN** a run succeeds but its changes can't be captured, so its performance ends `failed`
- **THEN** `troupe perform` exits 1, and standard output says the run succeeded but its changes couldn't be captured,
  so the performance failed

#### Scenario: A flow that stops at a step whose changes couldn't be captured
- **WHEN** a flow's step 2 of 3 succeeds but its changes can't be captured
- **THEN** step 3 doesn't run, the performance ends `failed`, and `troupe perform` exits 1

#### Scenario: A timed-out performance
- **WHEN** a step's run times out with nothing routed
- **THEN** `troupe perform` exits 1, and standard output says the step timed out, its work is held, and `troupe accept
  <performance>` or `troupe discard <performance>` settles it

#### Scenario: A timed-out performance with no work
- **WHEN** a step exits `timeout` with nothing routed, or exits to `stop`, before any step changed a file
- **THEN** standard output says where the performance ended and names only the commands that settle it, or that
  there's nothing to do, never `troupe accept` when there's no work to keep

#### Scenario: A discarding exit
- **WHEN** a step's run exits to `discard`
- **THEN** `troupe perform` exits 1, and standard output says the step's exit discarded the work

### Requirement: A performance is answered and settled only in its home
A performance's home SHALL be the clone or worktree where its step 1 ran, proven by the pid perform wrote into that
run's lease. Anywhere else, approve, reject, accept, discard and diff SHALL be refused with `performance.elsewhere`,
before anything is decided. In its home, a flow holding progress recorded elsewhere SHALL let only discard and diff through.

#### Scenario: Another clone answers
- **WHEN** a flow waits at its gate in clone A, and a person in clone B, which pulled its events, runs `troupe approve
  <performance>`
- **THEN** it is refused with `performance.elsewhere`, whose fix says to answer it in the clone that ran it, and nothing
  is recorded

#### Scenario: A step started elsewhere
- **WHEN** a flow's home finds one of its steps started in another clone
- **THEN** accept is refused with `performance.elsewhere`, and discard removes its work and worktrees here

### Requirement: A performance whose home is gone stays unfinished elsewhere
Nothing outside a performance's home SHALL end or settle it. Where some of its events reached another clone and its
home is gone, that clone's `troupe status` SHALL show it `unfinished elsewhere`, and its `performance.elsewhere`
refusal SHALL say that if that clone is gone, nothing needs doing, naming no command. Clearing such a performance is a
known gap (troupe#571).

#### Scenario: Its home is gone
- **WHEN** clone A, which ran a flow now waiting at its gate, is deleted, and a person in clone B, which pulled its
  events, runs `troupe approve <performance>`
- **THEN** it is refused with `performance.elsewhere`, whose fix says that if the clone that ran it is gone nothing
  needs doing, and nothing is recorded

### Requirement: A performance whose history isn't one line is split
A performance SHALL be split exactly when its events' chain has forked (spec: event-store, "Each performance's events
form one chain"): two branches each recorded something for it, after a common point, that the other didn't record
identically. Nothing SHALL infer it from the shape of its runs, and once split it SHALL stay split.

#### Scenario: Pending work beside a reject
- **WHEN** a flow's last step is left pending on one branch, it's rejected at step 1's gate on another, and the
  branches are merged
- **THEN** it's split, and accept is refused with `performance.split`

### Requirement: Status says what a split performance's branches left
Status SHALL show a split performance as split, saying what each branch left, such as "rejected on one; step 2 waiting
on two", and a run with no end as this clone reads it, with the notice `performance.split`. It SHALL list none of its
cues. Outside its home, it SHALL say only discard works, and only there.

#### Scenario: Rejected on one branch, completed on another
- **WHEN** a flow waits at its gate in its home, a person rejects it on one branch and approves it on another, where
  it completes, and the branches are merged
- **THEN** `troupe status` shows it split, with the outcome `split` and both ends, each with its branch, and the
  notice `performance.split`, and every other performance reads as before

#### Scenario: A later gate waiting on one branch
- **WHEN** a flow is rejected at step 1's gate on one branch and approved on another, where step 2 then waits at its
  gate, and the branches are merged
- **THEN** `troupe status` shows it split, `rejected; step 2 waiting on one`, and lists no cue for it

### Requirement: troupe picks none of what a split performance's branches left
approve, reject and accept naming a split performance SHALL be refused with `performance.split`. diff SHALL show a
run, and the performance's work only when a single run holds any. discard SHALL settle every run left open, one event
each, ending the performance `rejected` when nothing had ended it, and recording nothing on it otherwise; it SHALL
let a run with no end through unless it's running here, and name every run it settles with the worktree it removed.

#### Scenario: Two steps waiting
- **WHEN** a flow's step 1 is approved on two branches, so each has a step 2 waiting at its gate, and the branches are
  merged
- **THEN** approve and reject are refused with `performance.split`, and discard settles both step 2s and ends the
  performance `rejected`

#### Scenario: Work left on two branches
- **WHEN** a flow's step 2 failed with its work pending on each of two branches, and the branches are merged
- **THEN** accept is refused with `performance.split`, `troupe discard <performance>` settles both runs, recording
  nothing on the performance, and a second discard is refused with `performance.split`

### Requirement: A run whose own history forked reads forked
A worktree run whose own events forked across merged branches SHALL read with its changes in the state `forked` and
every end it holds: each end's changes state as that branch alone reads it, when it was recorded, its branch, and its
event file. It SHALL show no single settle time or kept files, and status SHALL give the notice `run.forked` for it.
Status, logs and diff SHALL read it alike.

#### Scenario: Approved on one branch, rejected on another
- **WHEN** a one-step flow's run waits at its gate, a person approves it on one branch, which lands its work, and
  rejects it on another, and the branches are merged
- **THEN** `troupe status` and `troupe logs <run>` show its changes `forked`, with an `accepted` and a `rejected` end,
  each with its branch and file, and status gives the notice `run.forked` naming both

#### Scenario: Diff of a forked run
- **WHEN** `troupe diff <run>` names that run
- **THEN** it shows the run's work, with its changes `forked`, not either branch's state

### Requirement: troupe records nothing on a run whose own history forked
approve, reject, accept and discard naming a run whose own history forked, or its performance, SHALL be refused with
`performance.split`, recording nothing. No refusal a person sees SHALL tell them to record a settling event.

#### Scenario: Settling a forked run
- **WHEN** a person runs approve, reject, accept or discard naming that run or its performance
- **THEN** each is refused with `performance.split`, nothing is recorded, and its message doesn't mention a settling
  event

#### Scenario: Recording on a forked run's stream
- **WHEN** troupe would record on a run whose stream forked, in a way no decision refused first
- **THEN** it's refused with `events.stream-forked`, naming the run, in troupe's words, and its fix doesn't mention a
  settling event

### Requirement: The sweep never removes a run's worktree that isn't settled
When a command removes a performance's remaining worktrees, it SHALL leave the worktree of every run whose changes
aren't settled once the command has recorded, whether settled by this command or before. A run's settle lock SHALL
be kept outside its lease, so taking it never changes how the run reads.

#### Scenario: A run the command didn't settle
- **WHEN** a command that settles one run of a performance finds another run whose changes are still open
- **THEN** that run's worktree is left in place

### Requirement: A performance's start records perform's timeout
When perform is given `--timeout`, the performance's start SHALL record it, and every actor step the performance runs,
including steps run when approve or resume carries a flow on, SHALL take it as its run timeout with source `flag`.
Without it, the performance's start SHALL record no timeout.

#### Scenario: A flow carried on keeps the flag
- **WHEN** a person runs `troupe perform review --timeout 3h`, the first step's gate waits, and the director approves
- **THEN** the second step's run records its run timeout as 10800 seconds with source `flag`

#### Scenario: No flag
- **WHEN** a person performs `tester` without `--timeout`
- **THEN** the performance's start holds no timeout

### Requirement: A performance's start is decided by its flow's decider
A perform's start SHALL be decided by the flow's decider, from the plan, the config version it requires and the checks
only this clone can make, as every other command on a flow is. What it records SHALL be checked by the event store,
by the store's own rules, before its first effect, the first step's worktree. A rehearsal SHALL run the same decision
and check, and record nothing.

#### Scenario: A start the store would refuse
- **WHEN** a person performs `review` and the store would refuse the start's batch
- **THEN** perform is refused with the store's error before any worktree is made, and nothing is recorded

#### Scenario: A rehearsal the store would refuse
- **WHEN** a person rehearses `review` while the store would refuse the start's batch
- **THEN** the rehearsal is refused with the same error, and nothing is recorded

### Requirement: An error names each settle command once, from the flow's decider
Every command an error's fix names to settle a performance's or a run's work SHALL come from the flow's decider, and
SHALL appear once in the fix.

#### Scenario: A run whose end couldn't be recorded
- **WHEN** a step's run can't start, its end can't be recorded either, and perform fails with `run.recording-failed`
- **THEN** the fix names `troupe discard <performance>` (or `<run>` for one actor's) once, as the decider gives it

#### Scenario: A flow left part-way
- **WHEN** perform fails at `review`'s worktree after `write` changed files
- **THEN** the fix names `troupe accept <performance>` and `troupe discard <performance>`, each once

### Requirement: A performance recorded by an older troupe reads as history, and only discard settles it
A performance recorded before this troupe's record shape SHALL be shown by `troupe status` and `troupe logs` as
recorded, marked `recorded by an older troupe`. While it's open, every command that would carry it on or settle it
SHALL be refused with `performance.recorded-before`, whose fix is `troupe discard <performance>`, and `troupe discard`
SHALL discard it. Nothing SHALL be recorded in the older shape.

#### Scenario: An ended old performance
- **WHEN** a theatre holds a performance that ended `completed` before the upgrade, and a person runs `troupe status`
- **THEN** it's listed with its runs and outcome, marked `recorded by an older troupe`, and no command is suggested

#### Scenario: An open old performance
- **WHEN** a performance recorded before the upgrade waits at a gate, and a person runs `troupe approve <performance>`
- **THEN** it is refused with `performance.recorded-before`, whose fix is `troupe discard <performance>`, and nothing
  is recorded

#### Scenario: Discarding an open old performance
- **WHEN** a person runs `troupe discard <performance>` on that performance
- **THEN** its worktrees are removed, its discard and end are recorded in this troupe's shape, and status shows it
  ended as history

### Requirement: A performance's start records where each exit routes
A step's exits SHALL each be recorded in the performance's start with where it routes: on to a step, to `land`, to
`discard` or `stop`, or to the performance's end `failed` or `timed-out`. The rest of the performance SHALL follow
these routes, whatever config says later.

#### Scenario: The start of a flow with named exits
- **WHEN** a person performs a flow whose step `review` has `next: {approve: land, amend: rewrite, reject: discard,
  failed: fix}`
- **THEN** the start records `review`'s exits `approve` to `land`, `amend` on to `rewrite`, `reject` to `discard`,
  `failed` on to `fix`, and `timeout` ending the performance `timed-out`

### Requirement: A failed, timed-out or stopped performance holds its work
A performance that ended `failed`, `timed-out` or `stopped` SHALL hold its work so far for `troupe accept
<performance>` or `troupe discard <performance>`, as a failed run's work is held today.

#### Scenario: A run that times out
- **WHEN** a person performs an actor whose run times out
- **THEN** the performance ends `timed-out`, in the same batch as the run's end, and the run's changes still wait for
  accept or discard

#### Scenario: A stopped performance
- **WHEN** the step `review`'s run exits `hold`, routed to `stop`, after `write` changed `src/a.txt`
- **THEN** the performance ends `stopped` in the batch of `review`'s end, `src/a.txt` is unchanged in the person's
  files, and `troupe accept <performance>` applies the work
