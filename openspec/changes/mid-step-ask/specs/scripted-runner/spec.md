## ADDED Requirements

### Requirement: A script can ask mid-step
A script's `tool` step MAY call `ask` when run start's `pausing` offers it. Its input SHALL be checked as any agent's
`ask` call is: a malformed one is an error result the step can expect, and a valid one pauses the run. Its `resumed`
MAY name `answer`, the answer as it would be given, and `by`, `role` or `reason` as text.

#### Scenario: Expecting ada's answer
- **WHEN** a `tool` step calls `ask` with a valid question and `resumed` `{"answer": "drop", "by": "human:ada"}`, and
  ada answers `drop`
- **THEN** the step passes once carried on, and the script goes on

#### Scenario: A malformed ask in a script
- **WHEN** a `tool` step calls `ask` with no recommendation and expects an error
- **THEN** the step passes, and the run doesn't pause
