## MODIFIED Requirements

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
- **WHEN** a flow asks a question at step 1, and a person runs `troupe resume <performance>`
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

### Requirement: A paused run records its pause and its resume
A run SHALL record at most one pause, before its end. A pause on a time SHALL end with a resume, and a pause on an
answer with an answer (spec: questions), each recorded at most once, after its pause and before the run's end, and
never both. A tool's run that paused SHALL be ended only after its resume or answer, or `cancelled` when its
performance is discarded. Any other order SHALL be refused as out of sequence.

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
