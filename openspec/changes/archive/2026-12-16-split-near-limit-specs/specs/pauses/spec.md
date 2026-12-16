## MODIFIED Requirements

### Requirement: Nothing carries a paused performance on by itself
A paused performance SHALL stay paused until a person resumes or answers it, however long after it's due, and SHALL
NOT time out by itself. A question's limit (spec: question-limits) SHALL take effect only when a person resumes.

#### Scenario: Long past due
- **WHEN** a wait was due two days ago and nobody has resumed it
- **THEN** the performance is still waiting, its cue due since then

#### Scenario: A question long past its deadline
- **WHEN** a question's deadline passed two days ago and nobody has resumed or answered it
- **THEN** the performance still asks it, and nothing has been recorded since it was asked

### Requirement: Resume is decided by the flow's decider
Resume SHALL be decided from the performance's recorded events, as the flow's other commands are. Resuming a
performance that isn't paused on a time SHALL be refused: one that asks a question as the question-limits spec says, and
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
