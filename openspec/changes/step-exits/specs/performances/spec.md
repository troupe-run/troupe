## MODIFIED Requirements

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

## ADDED Requirements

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
