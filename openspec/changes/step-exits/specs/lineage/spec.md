## MODIFIED Requirements

### Requirement: Approvals come only from a gate
An event's `approvals` SHALL be empty unless the event lets a run's work through its gate (spec: gates): the run's
acceptance at a gate, or `Run.ChangesApproved` between a flow's steps. Such an event SHALL hold the gate's approval,
whose actor is the event's own, naming its actor, a non-empty role, whether the actor held it (`holder`, a boolean),
and an RFC 3339 time in UTC. The event that lands a performance's work SHALL list its path's exits before it.

#### Scenario: A config change
- **WHEN** a person runs `troupe config set`
- **THEN** the change's lineage has `approvals` empty

#### Scenario: An accept without a gate
- **WHEN** a person accepts a failed run's pending changes
- **THEN** the acceptance's lineage has `approvals` empty

#### Scenario: An approval at a gate
- **WHEN** ada approves a single run's cue
- **THEN** the acceptance's lineage lists the run's exit `done` by its agent, then one approval, with ada as actor,
  role `director` and `holder` true, the same actor as the event's

#### Scenario: An approval between steps
- **WHEN** ada approves a flow's step waiting before its last
- **THEN** the step's `Run.ChangesApproved` has one approval, with ada as actor and role `director`, and lists no
  exits

## ADDED Requirements

### Requirement: The landing lists every exit on its path
The event that lands a performance's work SHALL list, before the gate's approval, one entry for each step's run on
its path, in the order they ran, naming the step, its visit (from 1), the exit it took, who took it (the agent, the
person who answered, or troupe) and when, and the role and `holder` when the step was taken as a role.

#### Scenario: The landing of a flow with named exits
- **WHEN** the flow `post` runs `write` (exit `done`), then `review` (its agent chooses `approve`, routed to `land`),
  and troupe keeps the work at `review`'s gate
- **THEN** the acceptance's approvals are `write` visit 1 `done` by writer's agent, `review` visit 1 `approve` by
  editor's agent, then troupe's approval in role `troupe`
