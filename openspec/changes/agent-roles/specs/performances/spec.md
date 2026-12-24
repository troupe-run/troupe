## ADDED Requirements

### Requirement: A performance's start records a role's step's agent
The performance's start SHALL record each step's `performer` as config gave it and, for a step whose performer is a
role, `role` (the role) and `actor` (the agent that held it then). A step whose performer is an actor SHALL record
neither. Carrying the performance on SHALL run the recorded agent, whatever config says later.

#### Scenario: The start of a flow with a role's step
- **WHEN** `claude-editor` holds `[editor]`, and a person performs `publish`, whose steps are `write`
  (`performer: writer`) and `review` (`performer: editor`)
- **THEN** the start records `write` with `performer: writer` alone, and `review` with `performer: editor`,
  `role: editor` and `actor: claude-editor`
