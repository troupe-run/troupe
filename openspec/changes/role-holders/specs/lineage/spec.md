## ADDED Requirements

### Requirement: An approval says whether its actor held the role
An approval without `holder`, or with one that isn't a boolean, SHALL be refused with `events.lineage-invalid`,
naming the approval, and nothing SHALL be written.

#### Scenario: An approval without holder
- **WHEN** an event is recorded whose lineage's approval has no `holder`, or one that isn't a boolean
- **THEN** recording fails with `events.lineage-invalid`, naming the approval, and nothing is written

## MODIFIED Requirements

### Requirement: Approvals come only from a gate
An event's `approvals` SHALL be empty unless the event lets a run's work through its gate (spec: gates): the run's
acceptance at a gate, or `Run.ChangesApproved` between a flow's steps. Such an event SHALL hold exactly one approval,
whose actor is the event's own actor. An approval SHALL name its actor, a non-empty role, whether the actor held the
role (`holder`, a boolean), and an RFC 3339 time in UTC.

#### Scenario: A config change
- **WHEN** a person runs `troupe config set`
- **THEN** the change's lineage has `approvals` empty

#### Scenario: An accept without a gate
- **WHEN** a person accepts a failed run's pending changes
- **THEN** the acceptance's lineage has `approvals` empty

#### Scenario: An approval at a gate
- **WHEN** ada approves a run's cue
- **THEN** the acceptance's lineage has one approval, with ada as actor, role `director` and `holder` true, the same
  actor as the event's

#### Scenario: An approval between steps
- **WHEN** ada approves a flow's step waiting before its last
- **THEN** the step's `Run.ChangesApproved` has one approval, with ada as actor and role `director`
