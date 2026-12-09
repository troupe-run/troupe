## ADDED Requirements

### Requirement: A declaration says whether a tool can be called mid-step
A tool's declaration MAY have `midStep`, holding the inputs an agent gives when it calls the tool mid-step, in the
same shape as `inputs`. A tool SHALL be callable mid-step exactly when its declaration has `midStep`, and its call's
result SHALL be its outputs. Only a tool that pauses SHALL have `midStep`.

#### Scenario: wait mid-step
- **WHEN** troupe reads `wait`'s declaration
- **THEN** its `midStep` has one required input, `for`, a duration

#### Scenario: wait-until mid-step
- **WHEN** troupe reads `wait-until`'s declaration
- **THEN** its `midStep` has one required input, `until`, a datetime with an offset required, and no `zone`

#### Scenario: ask isn't callable mid-step yet
- **WHEN** troupe reads `ask`'s declaration
- **THEN** it has no `midStep`

#### Scenario: A tool that doesn't pause with midStep
- **WHEN** a declaration has `pauses` false and a `midStep`
- **THEN** the schema refuses it

### Requirement: A mid-step wait is due from when it's called
A mid-step `wait` SHALL be due at the instant the call was recorded plus `for`, and a mid-step `wait-until` at
`until`. When one is already due as its pause is recorded, troupe SHALL carry the run on at once, in the same
command, recording the resume as on time, and the call's result SHALL say it was already due.

#### Scenario: A mid-step wait
- **WHEN** an agent calls `wait` with `{"for": "15m"}` at 14:32 in Sydney
- **THEN** its run's pause is due at `2026-12-07T14:47:00+11:00`

#### Scenario: A wait-until already past
- **WHEN** an agent calls `wait-until` with `{"until": "2026-12-01T09:00:00Z"}` on 7 December
- **THEN** the pause and its resume are recorded together, the run carries on in the same `perform`, which doesn't
  exit 4, and the call's result says it was already due
