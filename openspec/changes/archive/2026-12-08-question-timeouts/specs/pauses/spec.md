## MODIFIED Requirements

### Requirement: Nothing carries a paused performance on by itself
A paused performance SHALL stay paused until a person resumes or answers it, however long after it's due, and SHALL
NOT time out by itself. A question's limit (spec: questions) SHALL take effect only when a person resumes.

#### Scenario: Long past due
- **WHEN** a wait was due two days ago and nobody has resumed it
- **THEN** the performance is still waiting, its cue due since then

#### Scenario: A question long past its deadline
- **WHEN** a question's deadline passed two days ago and nobody has resumed or answered it
- **THEN** the performance still asks it, and nothing has been recorded since it was asked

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
