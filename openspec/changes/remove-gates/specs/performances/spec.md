## MODIFIED Requirements

### Requirement: A performance's start is recorded with its first run's start
A performance's start SHALL be recorded in the same batch as its first run's start, so that neither is ever recorded
without the other. It SHALL hold what was performed (`actor` or `flow`, and its name), its `start`, its steps by id (each
one's performer or tool, `next` and exits), the direction's reference, the config version, and its typed inputs, empty
when it has none. It SHALL record no approvers.

#### Scenario: The start of an actor's performance
- **WHEN** a person performs `tester`, which works in a worktree, with direction `fix the tests`
- **THEN** the performance's start says an actor named `tester` was performed, with `start: tester` and one step
  `tester` whose performer is `tester` and whose `done` lands, with no approvers
- **AND** its direction reference is the run's direction reference, and its config version is the run's

#### Scenario: The start of a flow's performance
- **WHEN** a person performs the flow `review` (`write` by writer, then `review` by reviewer)
- **THEN** the performance's start says a flow named `review` was performed, with `start: write`, the step `write`
  whose `done` goes on to `review`, and the step `review` whose `done` lands; each step's `failed` and `timeout` end
  the performance, and no step records approvers

#### Scenario: A start that can't be recorded
- **WHEN** a performance's batch can't be written because the config version it names is gone
- **THEN** neither the performance's start nor the run's start is recorded, and no worktree is made

#### Scenario: The start of a flow's performance with inputs
- **WHEN** a person performs the flow `release`, which declares `pr`, a number, with `--input pr=12`
- **THEN** the performance's start holds the input `pr` as the number 12, typed

#### Scenario: An actor's performance has no inputs
- **WHEN** a person performs `tester`
- **THEN** the performance's start holds empty inputs

### Requirement: A run is listed and summarised with its performance
`status` SHALL list one line per performance. A performance of one step SHALL be listed as its run, naming the
performance; a flow's line SHALL show its name and progress (the running, waiting or failed step, by its id, its
landing conflict, or its end), with each of its runs on its own indented line. Every run summary SHALL name the run's
performance and its step.

#### Scenario: Status names the performance and step
- **WHEN** a person runs `status <run>` for a run started by `troupe perform tester`
- **THEN** its summary names the performance `perform` printed, and the step `tester`

#### Scenario: Perform's result names the performance
- **WHEN** a person performs `tester` and its run ends
- **THEN** the run summary in perform's result names the performance and the step `tester`

#### Scenario: A flow waiting at a step
- **WHEN** the audition's flow `review` waits at its step `approve` and a person runs `troupe status`
- **THEN** one line names the performance, `review` and `waiting at step approve`, and lead's and reviewer's runs
  are listed under it

#### Scenario: A flow whose landing conflicted
- **WHEN** the flow `review`'s landing conflicts in `NOTES.md` and a person runs `troupe status`
- **THEN** its line reads `review  waiting for director: the landing conflicts in NOTES.md`

### Requirement: Settling a run ends a performance its perform left open
When a person's `accept` or `discard` settles a run whose performance has no end, the performance SHALL end in the
same batch: `completed` for an accept, `rejected` for a discard. This covers a landing that conflicted, a perform
that stopped after its run's end and before its landing, or before the run's end. A performance that has ended SHALL
record nothing more.

#### Scenario: Accepting after perform stopped before troupe's turn
- **WHEN** a run succeeds with changes, its perform stops before troupe's landing check runs, and a person runs
  `troupe accept <run>`
- **THEN** the acceptance and the performance's end, `completed`, are recorded together

#### Scenario: Discarding an interrupted run
- **WHEN** a person runs `troupe discard <run>` for a run whose perform stopped without recording its end
- **THEN** the discard and the performance's end, `rejected`, are recorded together

### Requirement: A performance id is taken wherever a run id is
Wherever a command or query takes a run, it SHALL also take a performance's full id, or a prefix of at least 8 hex
digits matching exactly one run or performance. `accept`, `discard` and `diff` SHALL act on its work as a whole;
`status` and `logs` SHALL show it and every step.

#### Scenario: Approving through the performance
- **WHEN** the audition's flow waits at its `approve` step and a person runs `troupe answer <performance> keep`
- **THEN** the `approve` step's run exits `keep`, and the flow's work lands through the landing check

#### Scenario: Accepting a conflicted landing through the performance
- **WHEN** a flow's landing conflicted, the person has fixed the conflict, and runs `troupe accept <performance>`
- **THEN** the landing run's work is accepted, and the performance ends `completed`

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

### Requirement: A performance is answered and settled only in its home
A performance's home SHALL be the clone or worktree where its step 1 ran, proven by the pid perform wrote into that
run's lease. Anywhere else, answer, resume, accept, discard and diff SHALL be refused with `performance.elsewhere`,
before anything is decided. In its home, a flow holding progress recorded elsewhere SHALL let only discard and diff through.

#### Scenario: Another clone answers
- **WHEN** a flow waits at its `approve` step in clone A, and a person in clone B, which pulled its events, runs
  `troupe answer <performance> keep`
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
- **WHEN** clone A, which ran a flow whose landing then conflicted, is deleted, and a person in clone B, which pulled
  its events, runs `troupe accept <performance>`
- **THEN** it is refused with `performance.elsewhere`, whose fix says that if the clone that ran it is gone nothing
  needs doing, and nothing is recorded

### Requirement: A performance whose history isn't one line is split
A performance SHALL be split exactly when its events' chain has forked (spec: event-store, "Each performance's events
form one chain"): two branches each recorded something for it, after a common point, that the other didn't record
identically. Nothing SHALL infer it from the shape of its runs, and once split it SHALL stay split.

#### Scenario: Pending work beside a reject
- **WHEN** a flow's last step is left pending on one branch, it's answered `throw-away` at its `approve` step on another, and the
  branches are merged
- **THEN** it's split, and accept is refused with `performance.split`

### Requirement: troupe picks none of what a split performance's branches left
answer, resume and accept naming a split performance SHALL be refused with `performance.split`. diff SHALL show a
run, and the performance's work only when a single run holds any. discard SHALL settle every run left open, one event
each, ending the performance `rejected` when nothing had ended it, and recording nothing on it otherwise; it SHALL
let a run with no end through unless it's running here, and name every run it settles with the worktree it removed.

#### Scenario: Two steps waiting
- **WHEN** a flow's landing conflicts on each of two branches, so each has its landing step waiting, and the branches are merged
- **THEN** accept is refused with `performance.split`, and discard settles both landing runs and ends the performance
  `rejected`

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
- **WHEN** a one-step flow's landing conflicts, a person accepts it on one branch, which lands its work, and
  discards it on another, and the branches are merged
- **THEN** `troupe status` and `troupe logs <run>` show its changes `forked`, with an `accepted` and a `discarded` end,
  each with its branch and file, and status gives the notice `run.forked` naming both

#### Scenario: Diff of a forked run
- **WHEN** `troupe diff <run>` names that run
- **THEN** it shows the run's work, with its changes `forked`, not either branch's state

### Requirement: troupe records nothing on a run whose own history forked
accept and discard naming a run whose own history forked, or its performance, SHALL be refused with
`performance.split`, recording nothing. No refusal a person sees SHALL tell them to record a settling event.

#### Scenario: Settling a forked run
- **WHEN** a person runs accept or discard naming that run or its performance
- **THEN** each is refused with `performance.split`, nothing is recorded, and its message doesn't mention a settling
  event

#### Scenario: Recording on a forked run's stream
- **WHEN** troupe would record on a run whose stream forked, in a way no decision refused first
- **THEN** it's refused with `events.stream-forked`, naming the run, in troupe's words, and its fix doesn't mention a
  settling event

### Requirement: A performance's start records perform's timeout
When perform is given `--timeout`, the performance's start SHALL record it, and every actor step the performance runs,
including steps run when answer or resume carries a flow on, SHALL take it as its run timeout with source `flag`.
Without it, the performance's start SHALL record no timeout.

#### Scenario: A flow carried on keeps the flag
- **WHEN** a person runs `troupe perform review --timeout 3h`, a step `confirm` asks a question first, and ada answers
  it
- **THEN** the next step's run records its run timeout as 10800 seconds with source `flag`

#### Scenario: No flag
- **WHEN** a person performs `tester` without `--timeout`
- **THEN** the performance's start holds no timeout

### Requirement: A performance recorded by an older troupe reads as history, and only discard settles it
A performance recorded before this troupe's record shape, such as one with approvers or gate events, SHALL be shown
by `troupe status` and `troupe logs` as recorded, marked `recorded by an older troupe`. While it's open, every
command that would carry it on or settle it SHALL be refused with `performance.recorded-before`, whose fix is
`troupe discard <performance>`, which SHALL discard it. Nothing SHALL be recorded in the older shape.

#### Scenario: An ended old performance
- **WHEN** a theatre holds a performance that ended `completed` before the upgrade, and a person runs `troupe status`
- **THEN** it's listed with its runs and outcome, marked `recorded by an older troupe`, and no command is suggested

#### Scenario: An ended performance that passed a gate
- **WHEN** a performance ended `completed` after director approved its gate, before the upgrade, and a person runs
  `troupe logs <performance>`
- **THEN** it shows its runs' events, the cue for `director` and the approval as recorded, marked `recorded by an
  older troupe`

#### Scenario: An open old performance
- **WHEN** a performance recorded before the upgrade waits at a gate, and a person runs `troupe accept <performance>`
- **THEN** it is refused with `performance.recorded-before`, whose fix is `troupe discard <performance>`, and nothing
  is recorded

#### Scenario: An open performance whose start records approvers
- **WHEN** a performance whose start records a step's approvers is paused on a question, and a person runs
  `troupe answer <performance> yes`
- **THEN** it is refused with `performance.recorded-before`, whose fix is `troupe discard <performance>`

#### Scenario: Discarding an open old performance
- **WHEN** a person runs `troupe discard <performance>` on that performance
- **THEN** its worktrees are removed, its discard and end are recorded in this troupe's shape, and status shows it
  ended as history

## ADDED Requirements

### Requirement: A performance ends once nothing more can happen in it
A performance's end SHALL be recorded once nothing more can happen in it: `completed` (it landed, or had no work to
keep), `failed` (a step exited `failed` unrouted, or its changes couldn't be captured), `timed-out` (a step exited
`timeout` unrouted), `stopped` (an exit routed to `stop`), `rejected` (its work was discarded) or `cancelled`. One
that waits on a question, a pause or a landing conflict, or whose `perform` stopped without an end, SHALL have none
yet.

#### Scenario: A run that succeeds without changes
- **WHEN** a person performs an actor whose run succeeds and changes nothing
- **THEN** the performance ends `completed`, in the same batch as the run's end

#### Scenario: Work the landing check keeps
- **WHEN** a worktree run succeeds with changes that apply cleanly at its landing
- **THEN** the performance ends `completed`, in the same batch as troupe's acceptance

#### Scenario: A failed run
- **WHEN** a person performs an actor whose run fails
- **THEN** the performance ends `failed`, in the same batch as the run's end, and the run's changes still wait for
  accept or discard

#### Scenario: A run whose changes couldn't be captured
- **WHEN** a worktree run succeeds and capturing its changes fails, so they're `uncaptured`
- **THEN** the performance ends `failed`, in the same batch as the run's end, since its work can never land

#### Scenario: A cancelled run
- **WHEN** a person presses Ctrl-C during a run
- **THEN** the performance ends `cancelled`, in the same batch as the run's end

#### Scenario: A landing that conflicted
- **WHEN** a flow's landing conflicts in `NOTES.md`
- **THEN** the performance has no end until a person accepts or discards it

#### Scenario: An exit to discard
- **WHEN** a step's run exits `reject`, routed to `discard`
- **THEN** the performance ends `rejected`, in the same batch as the run's end, and its worktrees are removed

### Requirement: Perform's exit code follows how the performance ended
`troupe perform` SHALL exit 0 when the performance ended `completed`, 4 when it waits (on a question, a pause or a
landing conflict), 130 when `cancelled`, and 1 otherwise, including `failed`, `timed-out`, `stopped` and `rejected`,
saying why on standard output. A `perform` refused before the run starts SHALL exit with its error's code.

#### Scenario: Cancelled with Ctrl-C
- **WHEN** a person cancels a run with Ctrl-C
- **THEN** `troupe perform` exits 130, on Linux, macOS and Windows

#### Scenario: A crashed run
- **WHEN** a run ends `crashed`
- **THEN** `troupe perform` exits 1

#### Scenario: A landing that conflicts
- **WHEN** a flow's landing conflicts in `NOTES.md`
- **THEN** `troupe perform` exits 4, and the exit-code table names 4 as waiting

#### Scenario: Kept at the landing
- **WHEN** `troupe perform lead` runs one step whose work applies cleanly at its landing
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

### Requirement: Status shows what each branch of a split performance left
Status SHALL show a split performance as split, saying what each branch left, such as "rejected on one; step approve
waiting on two", and a run with no end as this clone reads it, with the notice `performance.split`. It SHALL list
none of its questions or landing conflicts. Outside its home, it SHALL say only discard works, and only there.

#### Scenario: Rejected on one branch, completed on another
- **WHEN** a flow waits at its `approve` step in its home, a person answers it `throw-away` on one branch and `keep`
  on another, where it lands, and the branches are merged
- **THEN** `troupe status` shows it split, with the outcome `split` and both ends, each with its branch, and the
  notice `performance.split`, and every other performance reads as before

#### Scenario: A later step waiting on one branch
- **WHEN** a flow's first `ask` step is answered `throw-away` on one branch and `keep` on another, where its next step
  then waits on a question, and the branches are merged
- **THEN** `troupe status` shows it split, `rejected; step approve waiting on one`, and lists no question for it

## REMOVED Requirements

### Requirement: Answering a gate ends a waiting performance
**Reason**: Gates are removed (#898): `troupe approve` and `troupe reject` go, and nothing waits at a gate.
**Migration**: A landing conflict is settled by `troupe accept` (ending the performance `completed`) or
`troupe discard` (ending it `rejected`) (spec: landing-check, and "Settling a run ends a performance its perform left
open").

### Requirement: A performance ends once nothing more will happen in it
**Reason**: Its outcomes and scenarios named gates, which no longer exist (#898).
**Migration**: See "A performance ends once nothing more can happen in it": a landing conflict waits as a gate did.

### Requirement: Perform's exit code follows the performance's outcome
**Reason**: Its scenarios waited at and kept at a gate, which no longer exists (#898); `troupe approve` no longer
carries a flow on.
**Migration**: See "Perform's exit code follows how the performance ended": 4 still means waiting.

### Requirement: Status says what a split performance's branches left
**Reason**: Its scenarios answered gates, which no longer exist (#898); the rule is unchanged.
**Migration**: See "Status shows what each branch of a split performance left".
