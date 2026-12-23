## ADDED Requirements

### Requirement: A resumed agent's run carries on as the same run
Resuming a performance paused mid-step SHALL record the resume, then start the actor's runner again for the same run,
with config as it was at the performance's start, the conversation, and the call's result: the tool's outputs. The
run's events SHALL carry on its numbering. When the run ends, its exit and the flow's later steps, or its landing,
SHALL follow as if it had never paused. Rehearsing the resume SHALL show the step it carries on, then the steps after
it, and record nothing.

#### Scenario: tester carries on
- **WHEN** a person runs `troupe resume <performance>` once tester's 15-minute wait is due
- **THEN** the resume is recorded by that person, tester's runner gets its conversation and the wait's output as the
  call's result, tester carries on, and its run ends with its own outcome

#### Scenario: Cut short
- **WHEN** a person runs `troupe resume <performance> --now --reason "build is green"` five minutes into tester's wait
- **THEN** the resume is recorded as early, with that reason, and the call's result says `early` `yes`

#### Scenario: The landing after the run
- **WHEN** a one-actor performance of tester is resumed, and tester's run ends having changed `src/a.txt` before and
  after the pause
- **THEN** the landing check applies every change tester made, and the performance ends `completed`

#### Scenario: Rehearsing the resume
- **WHEN** a person runs `troupe resume <performance> --rehearse` once tester's wait is due, and tester is a flow's
  last step
- **THEN** the rehearsal shows tester's step, not that nothing more runs, and nothing is recorded

### Requirement: Resume is decided by the flow's decider over its recorded events
Resume SHALL be decided from the performance's recorded events, as the flow's other commands are. Resuming a
performance that isn't paused on a time SHALL be refused: one that asks a question as the question-limits spec says, and
otherwise with `performance.not-paused`, whose fix names only commands its state allows. While a performance is paused
on a time, accept SHALL be refused, its fix naming `troupe resume` and `troupe discard`, and diff SHALL show the work
so far.

#### Scenario: Resuming a flow whose landing conflicts
- **WHEN** a flow's landing conflicted in `NOTES.md`, and a person runs `troupe resume <performance>`
- **THEN** it is refused with `performance.not-paused`, whose fix names `troupe accept <performance>` and
  `troupe discard <performance>`

#### Scenario: Resuming a flow that asks
- **WHEN** a flow asks a question at step 1, with no limit or before its deadline, and a person runs
  `troupe resume <performance>`
- **THEN** it is refused with `performance.asking`, whose fix names `troupe question <performance>` and
  `troupe answer <performance>`

#### Scenario: Accepting a paused flow
- **WHEN** a flow is paused at step 2, and a person runs `troupe accept <performance>`
- **THEN** it is refused, and its fix names `troupe resume <performance>` and `troupe discard <performance>`

#### Scenario: Diff while paused
- **WHEN** a flow is paused at step 2 after step 1 changed `src/a.txt`, and a person runs `troupe diff <performance>`
- **THEN** it shows step 1's change to `src/a.txt`

#### Scenario: Diff while paused before any work
- **WHEN** a flow's first step is a wait, it's paused there, and a person runs `troupe diff <performance>`
- **THEN** it is refused with `run.not-a-worktree`, saying no step has changed files yet, and its fix names
  `troupe resume <performance>` and `troupe discard <performance>`

## MODIFIED Requirements

### Requirement: Perform exits 4 at a pause
Once a pause is recorded, `perform` SHALL stop straight away, without running the next step, and exit 4 (`WAITING`).
It SHALL write the step's waiting line, as status shows it, after `troupe: ` to standard error, and on standard
output that the performance waits and the command that carries it on.

#### Scenario: Performing a flow that waits
- **WHEN** a person performs the flow `write`, `pause` (wait 10m), `review`, and writer succeeds
- **THEN** writer's work goes on, `pause` records its pause, standard error says `step pause (wait): waiting until
  <time>`, reviewer doesn't start, perform says to run `troupe resume <performance>` and exits 4, and the performance
  has no end

#### Scenario: Performing an actor that waits mid-step
- **WHEN** a person performs tester, which calls `wait` for 15m halfway through
- **THEN** perform writes `troupe: tester called wait: waiting until 14:47`, says to run `troupe resume
  <performance>`, and exits 4, and tester's run has no end and nothing has landed

#### Scenario: A flow's step that waits mid-step
- **WHEN** a person performs a flow whose step `write`'s writer calls `wait` for 15m
- **THEN** perform writes `troupe: step write: writer called wait: waiting until 14:47` and exits 4

### Requirement: A paused performance is resumed only in its home
Resume SHALL be refused outside the performance's home, and while something drives the performance, as accept is.

#### Scenario: Resuming while it's being resumed
- **WHEN** this clone is carrying a flow on after a resume, and a person runs `troupe resume <performance>` again
- **THEN** it is refused with `performance.running`, whose fix names `troupe logs <performance> --follow`

## REMOVED Requirements

### Requirement: Resume is decided by the flow's decider
**Reason**: Restated without gates (#898) as "Resume is decided by the flow's decider over its recorded events".
**Migration**: None needed.

### Requirement: Resume carries an agent's run on as the same run
**Reason**: Restated without gates (#898) as "A resumed agent's run carries on as the same run".
**Migration**: None needed.
