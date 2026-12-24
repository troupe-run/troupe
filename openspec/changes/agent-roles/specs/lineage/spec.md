## ADDED Requirements

### Requirement: A role's step's exit approval is in the role, by its holder
In the landing's approvals (spec: lineage, "The landing lists every exit on its path"), the entry of a step whose
performer was a role SHALL carry the role and `holder: true`, and name as its actor who took the exit: the agent that
held the role, or troupe for `failed` and `timeout`. The entry of an actor's step SHALL carry neither.

#### Scenario: The landing of a flow with an agent's role
- **WHEN** the flow `publish` runs `write` (performer `writer`, exit `done`), then `review` (performer `editor`, held
  by `claude-editor`, which chooses `approve`, routed to `land`)
- **THEN** the landing's approvals list `write` visit 1 `done` by writer's agent with no role, then `review` visit 1
  `approve` by the agent `claude-editor`, role `editor`, `holder: true`
