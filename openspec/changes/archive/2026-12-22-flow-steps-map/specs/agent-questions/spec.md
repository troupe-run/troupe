# Spec Delta

## MODIFIED Requirements

### Requirement: An agent's question is shown as a flow's is, naming the agent
`perform`, `troupe status`, `troupe question` and `troupe logs` SHALL show an agent's open question as they show a
flow's, and SHALL name the actor that asked it.

#### Scenario: Perform's line
- **WHEN** writer, the flow's step `write`, asks and its run pauses
- **THEN** perform writes `troupe: step write: writer called ask: waiting for an answer from director` to standard
  error, and the headline, `troupe question <performance>` and `troupe answer <performance>` to standard output

#### Scenario: Reading it
- **WHEN** a person runs `troupe question <performance>` while writer asks
- **THEN** it shows the brief, the recommendation `drop` with "unused since 0.3", that writer asked it at the step `write`, and
  the command that answers it

#### Scenario: The log
- **WHEN** a person runs `troupe logs` on writer's run after ada answered
- **THEN** it shows writer's `ask` call, the question for director, ada's answer `drop` with "nobody uses it", then
  the carried-on part's events and the end, in that order
