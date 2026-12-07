# pauses Specification

## Purpose

Capability: `cap:cues`, `cap:performance`, `cap:cli`

Defines how a performance pauses on a cue and is carried on: what a pause records, `perform` exiting 4, `troupe
resume` and its refusals, cutting a wait short, and how status and logs show a waiting performance.

## Requirements

### Requirement: A pause is recorded with its cue
A tool that pauses SHALL record a pause on its run, with its cue, which is one of two kinds:
- a time: the absolute instant it's due, with the offset of the machine that recorded it, so it holds on any machine
  that reads it;
- an answer: the question as asked (spec: questions).

The run SHALL have no end while it's paused.

#### Scenario: A wait recorded
- **WHEN** a flow's step 2 is `wait` for 10m, and it starts at 14:22 in Sydney
- **THEN** step 2's run records a pause whose cue is a time due at `2026-12-05T14:32:00+11:00`, and no end

#### Scenario: A wait-until recorded
- **WHEN** a flow's step 2 is `wait-until` `09:00`, and it starts at 10:00 on 6 December in Sydney
- **THEN** step 2's run records a pause whose cue is a time due at `2026-12-07T09:00:00+11:00`, and no end

#### Scenario: Resumed on a machine in another zone
- **WHEN** that pause is resumed on a machine in Europe/London at 22:00 on 6 December, London time
- **THEN** it's due, since `2026-12-07T09:00:00+11:00` is 22:00 on 6 December in London, and the flow carries on

#### Scenario: A question recorded
- **WHEN** a flow's step 1 is `ask` with the headline "Ship it?"
- **THEN** step 1's run records a pause whose cue is an answer holding that question, and no end

### Requirement: Perform exits 4 at a pause
Once a pause is recorded, `perform` SHALL stop straight away, without running the next step, and exit 4 (`WAITING`).
It SHALL write `troupe: step <k>/<n> <tool>: waiting until <time>` to standard error, and on standard output that the
performance waits and the command that carries it on.

#### Scenario: Performing a flow that waits
- **WHEN** a person performs the flow writer, wait 10m, reviewer, and writer succeeds
- **THEN** writer's work goes on, step 2 records its pause, reviewer doesn't start, perform says to run `troupe resume
  <performance>` and exits 4, and the performance has no end

### Requirement: Nothing carries a paused performance on by itself
A paused performance SHALL stay paused until a person resumes or answers it, however long after it's due, and SHALL
NOT time out by itself. A question's limit (spec: questions) SHALL take effect only when a person resumes.

#### Scenario: Long past due
- **WHEN** a wait was due two days ago and nobody has resumed it
- **THEN** the performance is still waiting, its cue due since then

#### Scenario: A question long past its deadline
- **WHEN** a question's deadline passed two days ago and nobody has resumed or answered it
- **THEN** the performance still asks it, and nothing has been recorded since it was asked

### Requirement: Resume carries a paused performance on
`troupe resume <performance>`, given the performance or any of its runs by id or prefix, SHALL record the resume, with
who resumed it, end the paused step with its output, and run the remaining steps in the foreground, with config as it
was at the performance's start. It SHALL send perform's updates, print as `perform` does and exit as `perform` does
(0, 1, 4 or 130).

#### Scenario: Resuming once it's due
- **WHEN** a flow paused at step 2 by `wait 10m` is due, and a person runs `troupe resume <performance>`
- **THEN** step 2's run records the resume by that person and its end, step 3 runs, and resume exits as perform would

#### Scenario: Config edited while it waits
- **WHEN** a person changes step 3's actor's options while the flow waits, then resumes it
- **THEN** step 3 runs with the options the actor had when the performance started

#### Scenario: A second wait
- **WHEN** a flow's steps are wait 10m, writer, wait 1h, and a person resumes it after the first wait
- **THEN** writer runs, step 3 records its pause, and resume exits 4

### Requirement: Resume before it's due is refused
Resuming a paused performance before its cue is due SHALL be refused with `performance.not-due`, naming the instant
it's due, and a fix naming `troupe resume <performance> --now --reason "…"`. Nothing SHALL be recorded.

#### Scenario: Five minutes into ten
- **WHEN** a person runs `troupe resume <performance>` five minutes into a ten-minute wait
- **THEN** it is refused with `performance.not-due`, naming when it's due and `--now`, and the performance still waits

### Requirement: Resume --now cuts a wait short
`troupe resume <performance> --now --reason "…"` SHALL carry a paused performance on before it's due, recording the
resume as early, with who did it and the reason. `--now` without `--reason` SHALL be refused as a usage error. `--now`
on a cue already due SHALL resume it as on time. Without `--now`, `--reason` is optional and recorded when given.

#### Scenario: Cutting a wait short
- **WHEN** a person runs `troupe resume <performance> --now --reason "the build is green"` five minutes into a wait
- **THEN** the resume is recorded as early, by that person, with that reason, and the next step runs

#### Scenario: --now without a reason
- **WHEN** a person runs `troupe resume <performance> --now`
- **THEN** it is refused as a usage error naming `--reason`, and nothing is recorded

### Requirement: Resume is decided by the flow's decider
Resume SHALL be decided from the performance's recorded events, as the flow's other commands are. Resuming a
performance that isn't paused on a time SHALL be refused: one that asks a question as the questions spec says, and
otherwise with `performance.not-paused`, whose fix names only commands its state allows. While a performance is paused
on a time, approve, reject and accept SHALL be refused, their fix naming `troupe resume` and `troupe discard`, and diff
SHALL show the work so far.

#### Scenario: Resuming a flow waiting at a gate
- **WHEN** a flow waits at step 1's gate for director, and a person runs `troupe resume <performance>`
- **THEN** it is refused with `performance.not-paused`, whose fix names `troupe approve <performance>` and
  `troupe reject <performance>`

#### Scenario: Resuming a flow that asks
- **WHEN** a flow asks a question at step 1, with no limit or before its deadline, and a person runs
  `troupe resume <performance>`
- **THEN** it is refused with `performance.asking`, whose fix names `troupe question <performance>` and
  `troupe answer <performance>`

#### Scenario: Approving a paused flow
- **WHEN** a flow is paused at step 2, and a person runs `troupe approve <performance>`
- **THEN** it is refused, and its fix names `troupe resume <performance>` and `troupe discard <performance>`

#### Scenario: Diff while paused
- **WHEN** a flow is paused at step 2 after step 1 changed `src/a.txt`, and a person runs `troupe diff <performance>`
- **THEN** it shows step 1's change to `src/a.txt`

#### Scenario: Diff while paused before any work
- **WHEN** a flow's first step is a wait, it's paused there, and a person runs `troupe diff <performance>`
- **THEN** it is refused with `run.not-a-worktree`, saying no step has changed files yet, and its fix names
  `troupe resume <performance>` and `troupe discard <performance>`

### Requirement: Discarding a paused performance throws its work away
`troupe discard <performance>` on a paused performance SHALL discard the work so far, removing its worktrees, end the
paused run `cancelled` and end the performance `rejected`, in one batch. Naming one of a multi-step flow's runs SHALL
be refused as for any flow, naming the performance.

#### Scenario: Discarding while a wait is paused
- **WHEN** writer changed `src/a.txt`, step 2's wait is paused, and a person runs `troupe discard <performance>`
- **THEN** writer's changes are discarded and its worktree removed, the wait's run ends `cancelled`, the performance
  ends `rejected`, and the theatre's files are unchanged

#### Scenario: Discarding a paused flow of tools alone
- **WHEN** a flow's only step, a wait, is paused, and a person runs `troupe discard <performance>`
- **THEN** the wait's run ends `cancelled`, and the performance ends `rejected`

### Requirement: A paused performance is resumed only in its home
Resume SHALL be refused outside the performance's home, and while something drives the performance, as approve is.

#### Scenario: Resuming while it's being resumed
- **WHEN** this clone is carrying a flow on after a resume, and a person runs `troupe resume <performance>` again
- **THEN** it is refused with `performance.running`, whose fix names `troupe logs <performance> --follow`

### Requirement: Ctrl-C before a resume is recorded leaves it paused
A Ctrl-C after resume has started but before its resume is recorded SHALL record nothing: the performance SHALL still
be paused, and resume SHALL exit 130.

#### Scenario: Interrupted before recording
- **WHEN** a person presses Ctrl-C while resume waits for the performance's claim
- **THEN** nothing is recorded, the performance still waits, and resume exits 130

### Requirement: Resume can be rehearsed
`troupe resume <performance> --rehearse` SHALL make every check resume makes, the due time included, show the
remaining steps as perform's rehearsal does, and record nothing.

#### Scenario: Rehearsing a resume
- **WHEN** a person rehearses resuming a due performance whose remaining step is reviewer
- **THEN** it shows reviewer's step as it would start, and nothing is recorded

### Requirement: Status shows what a waiting performance waits for
A paused performance's state SHALL be `waiting`, and its summary SHALL carry its cue: the step, the tool and the
instant it's due. The CLI SHALL show it as `step <k>/<n> <tool>: waiting until <time>` before it's due, and `due since
<time>` once it is: the time of day alone when it's today in the reader's zone, else with its date.

#### Scenario: A wait shown before it's due
- **WHEN** a person runs `troupe status` at 14:25 while a flow waits at step 2 of 3 until 14:32 today
- **THEN** the performance's line says `step 2/3 wait: waiting until 14:32`

#### Scenario: A wait shown once it's due
- **WHEN** a person runs `troupe status` at 14:40 for the same performance
- **THEN** its line says `step 2/3 wait: due since 14:32`

#### Scenario: A wait-until shown before tomorrow's time
- **WHEN** a person runs `troupe status` at 10:00 on 6 December while a flow waits at step 2 of 3 on `wait-until`
  until 09:00 on 7 December
- **THEN** the performance's line says `step 2/3 wait-until: waiting until 2026-12-07 09:00`

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` while a flow waits at step 2
- **THEN** the performance's state is `waiting`, and its cue names step 2, `wait` and the instant it's due

### Requirement: Logs show the pause and the resume
A tool run's log SHALL show its pause, with its cue, and its resume, with who resumed it and, when it was early, that
it was cut short and why, in the order they were recorded.

#### Scenario: Logs of a wait cut short
- **WHEN** a person runs `troupe logs` on a wait run resumed with `--now --reason "the build is green"`
- **THEN** it shows the pause until its due time, then the early resume by that person with that reason, then the end

### Requirement: A paused run records its pause and its resume
A run SHALL record at most one pause, before its end. A pause on a time SHALL end with a resume, and a pause on an
answer with an answer (spec: questions), each recorded at most once, after its pause and before the run's end, and
never both. A tool's run that paused SHALL be ended only after its resume or answer, `cancelled` when its performance
is discarded, or `failed` with no answer when its question timed out (spec: questions). Any other order SHALL be
refused as out of sequence.

#### Scenario: A resume with no pause
- **WHEN** troupe would record a resume on a run that never paused
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

#### Scenario: A resume of a question
- **WHEN** troupe would record a resume on a run paused on an answer cue
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

#### Scenario: Ending a run still paused
- **WHEN** troupe would record a `succeeded` end of a tool's run that paused and wasn't resumed
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

#### Scenario: Cancelling a paused run
- **WHEN** a paused performance is discarded
- **THEN** its paused run's end is recorded `cancelled`, with no resume

#### Scenario: Failing a wait
- **WHEN** troupe would record a `failed` end of a run paused on a time cue, with no resume
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded
