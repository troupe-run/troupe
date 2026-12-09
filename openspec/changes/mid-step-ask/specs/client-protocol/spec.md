## ADDED Requirements

### Requirement: The logs result holds the answer to an agent's question
The `logs` result's `log`, and following's updates, SHALL hold an entry of kind `run-answered` for an answer to an
agent's question, after its `run-paused` entry: who answered, the role, the answer, their reason, whether it was the
recommendation, and when it was recorded. It SHALL have no `seq`.

#### Scenario: A log with an agent's question
- **WHEN** a client reads the `logs` result of writer's run, which called `ask` as call `c3` and was answered by ada
- **THEN** its `log` holds the `tool_call` event and the paused `result`, then an entry of kind `run-paused` whose cue
  holds the question, then one of kind `run-answered` naming ada, `director`, the answer and her reason, then the
  carried-on part's events
- **AND** the result validates against the `logs` result schema


### Requirement: An agent's open question names its actor
The question result, status's open questions and a waiting performance's cue SHALL carry `actor`, the actor whose
agent asked, for a question asked mid-step, and SHALL NOT carry it for a flow's `ask` step.

#### Scenario: Status's question from writer
- **WHEN** writer asks mid-step at step 1, and a surface sends a status request
- **THEN** the result's `questions` entry names `writer` as its actor, and validates against the status result schema

#### Scenario: A flow's ask step
- **WHEN** a flow's `ask` step asks at step 1, and a surface sends a status request
- **THEN** the result's `questions` entry has no `actor`
