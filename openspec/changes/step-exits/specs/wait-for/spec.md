## MODIFIED Requirements

### Requirement: A wait-for can have a time limit that fails its step
A wait-for step MAY set `timeout` beside `tool:`, in a question's form, recorded with the pause. A wait-for step's
`onTimeout` SHALL be refused, with the fix that routes its `timeout` exit; an actor's and the theatre's
`waitFor.onTimeout`, for an agent's mid-step call, SHALL take only `fail`. A resume at or after the deadline that
doesn't see the transition SHALL record the observation and `wait-for.timed-out`, and the step SHALL exit `timeout`;
one that sees it SHALL carry on.

#### Scenario: A limit set
- **WHEN** a person sets a wait-for step with `timeout: 2d`
- **THEN** config holds it, and its pause records the limit with its deadline

#### Scenario: Recommendation refused
- **WHEN** a person sets a wait-for step with `onTimeout: recommendation`, or `onTimeout: fail`
- **THEN** it is refused, naming the step's `onTimeout` and that its deadline takes its `timeout` exit, with the fix
  `troupe config set flows.<flow>.steps.<step>.next.timeout <step or end>`, and nothing is recorded

#### Scenario: Still open after the deadline
- **WHEN** a person resumes after the deadline and PR 12 is still open, and the step routes no `timeout`
- **THEN** the observation and `wait-for.timed-out` are recorded, the step exits `timeout`, and the performance ends
  `timed-out`

#### Scenario: Merged, seen after the deadline
- **WHEN** a person resumes after the deadline and PR 12 was merged
- **THEN** the step ends with its output and the next step starts

### Requirement: A wait-for whose limit fails its step exits timeout
When `troupe resume` fails a wait-for step at or after its deadline, the step's run SHALL record exit `timeout`, in
the batch of its `failed` end, and the exit SHALL go where the step routes it. A wait-for that sees its transition
SHALL exit `done`.

#### Scenario: Still open after the deadline
- **WHEN** a person resumes the wait-for step `merged` after its deadline and PR 12 is still open
- **THEN** `merged`'s run ends `failed` and records exit `timeout`, and the performance ends `timed-out`

#### Scenario: Merged before the deadline
- **WHEN** a person resumes the wait-for step `merged` and PR 12 was merged
- **THEN** `merged`'s run ends with its output and records exit `done`, and the next step starts

#### Scenario: A timeout routed
- **WHEN** the wait-for step `merged` has `next: {done: deploy, timeout: chase}` and resume finds PR 12 still open
  after its deadline
- **THEN** `merged`'s run exits `timeout`, and the step `chase` starts
