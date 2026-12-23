# pauses Specification

## Purpose

Capability: `cap:cues`, `cap:performance`, `cap:cli`

Defines how a performance pauses on a cue and is carried on: what a pause records, `perform` exiting 4, `troupe
resume` and its refusals, cutting a wait short, and how status and logs show a waiting performance.

## Requirements

### Requirement: A pause is recorded with its cue
A tool that pauses, as a step or mid-step, SHALL record a pause on its run with its cue, one of three kinds:
- a time: the instant it's due, with the recording machine's offset, so it holds on any machine;
- an answer: the question as asked (spec: questions);
- an event: the source, the pull request and its repository, the transition, and any time limit (spec: wait-for).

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

#### Scenario: A mid-step wait recorded
- **WHEN** tester, offered `wait`, calls `wait` with `{"for": "15m"}` at 14:32 in Sydney
- **THEN** tester's own run records a pause whose cue is a time due at `2026-12-07T14:47:00+11:00`, and no end

#### Scenario: A wait-for recorded
- **WHEN** a flow's step 2 is `wait-for` PR 12 in `troupe-run/troupe` to merge, and PR 12 is open when it starts
- **THEN** step 2's run records the observation, then a pause whose cue is an event naming github, PR 12 in
  `troupe-run/troupe` and `merged`, and no end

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

### Requirement: Nothing carries a paused performance on by itself
A paused performance SHALL stay paused until a person resumes or answers it, however long after it's due, and SHALL
NOT time out by itself. A question's limit (spec: question-limits) SHALL take effect only when a person resumes.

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
`--now` on a performance waiting for an event SHALL be refused with `performance.cannot-cut-short`, recording nothing
(spec: wait-for).

#### Scenario: Cutting a wait short
- **WHEN** a person runs `troupe resume <performance> --now --reason "the build is green"` five minutes into a wait
- **THEN** the resume is recorded as early, by that person, with that reason, and the next step runs

#### Scenario: --now without a reason
- **WHEN** a person runs `troupe resume <performance> --now`
- **THEN** it is refused as a usage error naming `--reason`, and nothing is recorded

#### Scenario: --now on a wait-for
- **WHEN** a person runs `troupe resume <performance> --now --reason "merged by hand"` on a performance waiting for
  PR 12 to merge
- **THEN** it is refused with `performance.cannot-cut-short`, and nothing is recorded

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
Resume SHALL be refused outside the performance's home, and while something drives the performance, as accept is.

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
A paused performance's state SHALL be `waiting`, its summary's cue naming the step's id, the tool, the actor
mid-step, and the instant it's due. The CLI SHALL show `step <step> (<tool>): waiting
until <time>` for a tool step (no brackets when the id is the tool's name), `step <step>: <actor> called <tool>: ...`
mid-step in a flow and `<actor> called <tool>: ...` for one actor's, and `due since <time>` once due: the time of day
alone when it's today in the reader's zone, else with its date.

#### Scenario: A wait shown before it's due
- **WHEN** a person runs `troupe status` at 14:25 while a flow waits at its step `pause`, a wait, until 14:32 today
- **THEN** the performance's line says `step pause (wait): waiting until 14:32`

#### Scenario: A wait shown once it's due
- **WHEN** a person runs `troupe status` at 14:40 for the same performance
- **THEN** its line says `step pause (wait): due since 14:32`

#### Scenario: A wait-until shown before tomorrow's time
- **WHEN** a person runs `troupe status` at 10:00 on 6 December while a flow waits at its step `monday`, a
  `wait-until`, until 09:00 on 7 December
- **THEN** the performance's line says `step monday (wait-until): waiting until 2026-12-07 09:00`

#### Scenario: A step named for its tool
- **WHEN** a flow waits at its step `wait`, a wait, until 14:32 today, and a person runs `troupe status` at 14:25
- **THEN** the performance's line says `step wait: waiting until 14:32`

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` while a flow waits at its step `pause`
- **THEN** the performance's state is `waiting`, and its cue names the step `pause`, `wait` and the instant it's due

#### Scenario: A mid-step wait shown
- **WHEN** a person runs `troupe status` at 14:35 while tester, the flow's step `test`, waits mid-step until 14:47
  today
- **THEN** the performance's line says `step test: tester called wait: waiting until 14:47`, and its JSON cue names
  the step `test`, `tester`, `wait` and the instant

### Requirement: Logs show the pause and the resume
A run's log SHALL show each pause, with its cue, and its resume, with who resumed it and, when it was early, that it
was cut short and why, in the order they were recorded among the run's events.

#### Scenario: Logs of a wait cut short
- **WHEN** a person runs `troupe logs` on a wait run resumed with `--now --reason "the build is green"`
- **THEN** it shows the pause until its due time, then the early resume by that person with that reason, then the end

#### Scenario: Logs of a mid-step wait
- **WHEN** a person runs `troupe logs` on tester's run, which called `wait`, was resumed, and finished
- **THEN** it shows tester's events up to the `wait` call, the pause until its due time, the resume, the call's
  result, tester's later events and the end

### Requirement: A paused run records its pause and its resume
A tool's run SHALL record at most one pause, an actor's run any number, one at a time. A time pause SHALL end with a
resume, an answer pause with an answer, an event pause with a resume after a reached observation. Only an event
pause MAY record observations. A paused run SHALL end only after its resume or answer, `failed` after a time limit's
notice, or `cancelled` on discard. Any other order SHALL be refused as out of sequence.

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

#### Scenario: An agent that waits twice
- **WHEN** tester calls `wait`, is resumed, and later calls `wait` again
- **THEN** its run records a pause, a resume, then a second pause, and is still open

#### Scenario: A second pause before the first is resumed
- **WHEN** troupe would record a pause on an actor's run whose last pause has no resume
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

#### Scenario: A wait-for resumed before it's seen
- **WHEN** troupe would record a resume on a run waiting on an event whose observations since its pause are all
  not reached
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

#### Scenario: An observation on a run waiting for time
- **WHEN** troupe would record an observation on a run paused on a time cue
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

### Requirement: An agent's pausing call pauses its own run
When an agent's runner pauses on a pausing tool's call, troupe SHALL record a pause on the agent's own run, by the
agent, holding the cue, the call (its id, the tool and the input), the conversation's reference, and what the part of
the run before it used: its transcript, standard error, result, active time, audit and shared-state findings.

#### Scenario: What tester's pause holds
- **WHEN** tester calls `wait` as call `c7` and its runner pauses
- **THEN** its run's pause names `c7`, `wait` and `{"for": "15m"}`, the conversation's `sha256:` reference, and the
  paused part's transcript, standard error and result

#### Scenario: A malformed call doesn't pause
- **WHEN** tester calls `wait-until` with `{"until": "09:00"}`
- **THEN** the call's result is an error naming the form, tester goes on, and nothing is paused

### Requirement: Time paused doesn't count against a run's timeout
A run carried on after a pause SHALL have, as its time limit, the run's timeout less the active time its earlier parts
used.

#### Scenario: A resumed run near its limit
- **WHEN** the run timeout is 60 minutes, tester ran 50 minutes, waited two days, and was resumed
- **THEN** its resumed part is stopped with `timed-out` after 10 more minutes

### Requirement: A waiting run keeps its workspace and scratch directory
While an actor's run waits mid-step, its worktree and its scratch directory SHALL be kept, and the resumed run SHALL
work in the same paths. A scratch directory removed while it waited SHALL be made again, empty, with a notice saying
its files were lost. A recorded scratch path that isn't one troupe makes SHALL never be run in or removed: the run SHALL
get a new scratch directory, with the same notice, and discarding it SHALL leave that path, with a notice naming it.

#### Scenario: Notes in scratch
- **WHEN** tester writes `notes.md` in its scratch directory, waits and is resumed
- **THEN** the resumed run's scratch directory is the same path, and `notes.md` is still there

#### Scenario: Scratch removed while it waited
- **WHEN** the machine restarted while tester waited, and its scratch directory is gone
- **THEN** resume makes it again, empty, and the run's log has a notice saying its scratch files were lost

#### Scenario: A recorded scratch path troupe didn't make
- **WHEN** tester's pause names a scratch directory outside the scratch root, as an edited event could
- **THEN** resume runs tester in a new scratch directory, with a notice, and discarding tester leaves that path as it
  is, with a notice naming it

### Requirement: A resumed run's changes and audit cover the whole run
An actor's run that paused SHALL, when it ends, record its changes against the workspace it started from, and its
audit and shared-state findings SHALL include every part of the run. Its effect check SHALL be judged against the
workspace as it was at the run's start. Changes made in the theatre's shared state while it waited SHALL NOT be blamed
on the run.

#### Scenario: Changes either side of a pause
- **WHEN** tester changes `src/a.txt`, waits, is resumed and changes `src/b.txt`
- **THEN** its run's changes hold both files

#### Scenario: A branch made before the pause
- **WHEN** tester makes a branch, waits, is resumed and ends without changing anything shared
- **THEN** its run's shared-state findings name the branch as added

#### Scenario: A branch made while it waited
- **WHEN** a person makes a branch in the theatre while tester waits
- **THEN** tester's run's shared-state findings don't name it

#### Scenario: An expected file written before the pause
- **WHEN** tester expects `report.md`, writes it, waits, is resumed and ends without touching it again
- **THEN** its effect check passes

#### Scenario: A change outside the effects before the pause
- **WHEN** tester, in the theatre, writes `src/a.txt`, which its effects don't allow, waits, is resumed and writes only
  files they allow
- **THEN** its run ends `failed` with `effects.outside-declared`, naming `src/a.txt` among the changes outside its
  effects

### Requirement: A flow's step carried on keeps what it's built on
A flow's step carried on after a pause SHALL be built on the steps before it, and the steps after it on the work so
far, whether the carried-on step changed anything or not, as if it had never paused.

#### Scenario: A paused step in the middle of a flow
- **WHEN** writer, then tester, then reviewer are a flow's steps, and tester waits mid-step and is resumed
- **THEN** tester carries on built on writer's work, and reviewer is built on both

### Requirement: An actor's outputs come only from its run's end

An actor's outputs SHALL be those its run's end carries, as for a run that never paused. Outputs a paused result
carries SHALL NOT be recorded, and a part carried on after a pause SHALL start with no outputs set.

#### Scenario: Outputs set before a pause aren't kept

- **GIVEN** tester declares the output `verdict`, and its agent sets `verdict` to `pass`, then calls `wait` with `for`
  `15m`
- **WHEN** tester's run is resumed, and its agent finishes without setting `verdict` again
- **THEN** `Run.Paused`'s part result holds no outputs, and the run ends succeeded with no outputs

#### Scenario: Outputs set after the resume are kept

- **GIVEN** tester's agent set `verdict` to `pass` before calling `wait`
- **WHEN** tester's run is resumed, and its agent sets `verdict` to `fail` and finishes
- **THEN** the run ends succeeded with `verdict` `fail`

### Requirement: Resume refuses what it can't carry on
Resuming an actor's run SHALL be refused, recording nothing, with `run.cannot-carry-on` naming what's missing and that
`troupe discard <performance>` ends it, when its conversation isn't in the artifact store, its worktree is gone, or the
VCS no longer has the tree it started from.

#### Scenario: The conversation is gone
- **WHEN** a person clears the artifact store while tester waits, then runs `troupe resume <performance>`
- **THEN** it is refused with `run.cannot-carry-on`, naming the conversation's reference and `troupe discard`, and
  tester still waits

### Requirement: A mid-step pause already due carries on in the same command
When the cue of a mid-step pause is already due as it's recorded, troupe SHALL record its resume, as on time and by
troupe, and carry the run on in the same command, without exiting 4.

#### Scenario: A zero wait
- **WHEN** tester calls `wait` with `{"for": "0s"}`
- **THEN** its run records the pause and the resume, tester carries on with the wait's output, and perform goes on

### Requirement: Discarding a run waiting mid-step removes its work
Discarding a performance whose actor's run waits mid-step SHALL end that run `cancelled`, discard the work so far,
including that run's worktree, remove its scratch directory, and end the performance `rejected`.

#### Scenario: Discarding a waiting tester
- **WHEN** tester changed `src/a.txt` and waits mid-step, and a person runs `troupe discard <performance>`
- **THEN** tester's run ends `cancelled`, its worktree and scratch directory are removed, the performance ends
  `rejected`, and the theatre's files are unchanged

### Requirement: An agent's run paused on a question is carried on by its answer
An agent's run paused on an answer cue SHALL be carried on by an answer, recorded on the run, never by a resume
before its deadline. Its next part SHALL start as a resumed part does, with the answer as the call's result, and the
run MAY pause again later.

#### Scenario: Asking, then waiting
- **WHEN** writer asks, ada answers, and writer later calls `wait` in the same run
- **THEN** writer's run records the pause on the question, ada's answer, the carried-on part, then a pause on the
  wait, and a resume carries it on as for any wait

#### Scenario: Resuming a question before its deadline
- **WHEN** writer's question has no limit, and a person runs `troupe resume <performance>`
- **THEN** it is refused with `performance.asking`, naming `troupe question` and `troupe answer`, and nothing is
  recorded

### Requirement: A recommendation that stops fitting as it's recorded fails the run
When an agent's question's recommendation fitted its type when the runner checked it, but no longer fits when troupe
records the question, troupe SHALL end the run `failed` with the `question.no-longer-fits` notice naming the field and
the bounds, and record no question.

#### Scenario: Past midnight between the call and its pause
- **WHEN** an agent's question's answer is a date from today, recommending today, and the day changes between the
  runner's check and troupe's
- **THEN** the run ends `failed` with `question.no-longer-fits`, and no question is recorded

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
