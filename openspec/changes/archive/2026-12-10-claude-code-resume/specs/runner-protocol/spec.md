## MODIFIED Requirements

### Requirement: The resume capability says a runner can carry a run on
The host SHALL offer the capability `resume` at `initialize`. A runner that accepts it SHALL be able to pause a run on
a pausing tool's call and to carry the same run on from its conversation when started again. A runner that can't
SHALL NOT accept it.

#### Scenario: A runner that keeps its conversation
- **WHEN** troupe offers `resume` to a runner that holds its conversation and can write it out and read it back
- **THEN** the runner's answer names `resume`

#### Scenario: A runner whose engine keeps the conversation
- **WHEN** troupe offers `resume` to the Claude Code runner, whose engine keeps the session the runner stores and
  restores
- **THEN** its answer names `resume`

#### Scenario: A runner that can't
- **WHEN** troupe offers `resume` to a runner that can't write its conversation out
- **THEN** its answer doesn't name `resume`
