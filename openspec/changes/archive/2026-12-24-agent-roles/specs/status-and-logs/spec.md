## ADDED Requirements

### Requirement: A role's step's exit names its agent and the role
For a step whose performer was a role, when its agent chose the exit, `troupe status <performance>` and
`troupe logs <performance>` SHALL name the agent and the role after the exit and its reason:
`exit: approve ("reads well") by claude-editor, as editor, to land`. An exit troupe took (`failed`, `timeout`) and
an actor's step's exit SHALL read as they do without roles. Status's JSON SHALL carry, on each run's exit, who took
it and the role, when its step's performer was a role.

#### Scenario: An agent's role chooses an exit
- **WHEN** at the step `review` (performer `editor`, held by `claude-editor`) the agent chose `approve` with the reason
  "reads well", routed to `land`
- **THEN** status and logs show `exit: approve ("reads well") by claude-editor, as editor, to land`

#### Scenario: troupe takes the exit at a role's step
- **WHEN** the run at the role step `review` timed out, with `timeout` unrouted
- **THEN** status shows `exit: timeout, ending the performance timed-out`, as for any step
