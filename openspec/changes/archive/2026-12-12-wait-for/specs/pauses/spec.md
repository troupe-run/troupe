## MODIFIED Requirements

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
