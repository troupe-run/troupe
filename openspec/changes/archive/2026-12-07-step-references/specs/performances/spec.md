## MODIFIED Requirements

### Requirement: A performance's start is recorded with its first run's start
A performance's start SHALL be recorded in the same batch as its first run's start, so that neither is ever recorded
without the other. It SHALL hold what was performed (`actor` or `flow`, and its name), its steps in order (each step's
actor, and its approvers with where they came from: `step`, `actor` or `default`), the direction's reference, the
config version, and its inputs as typed values (spec: step-references), empty when it has none.

#### Scenario: The start of an actor's performance
- **WHEN** a person performs `tester`, which sets no approvers and works in a worktree, with direction `fix the tests`
- **THEN** the performance's start says an actor named `tester` was performed, with one step whose actor is `tester`
  and whose approvers are `troupe, director` from the `default`
- **AND** its direction reference is the run's direction reference, and its config version is the run's

#### Scenario: The start of a flow's performance
- **WHEN** a person performs the flow `review` (writer, then reviewer with `approvers: [director]`)
- **THEN** the performance's start says a flow named `review` was performed, with two steps: writer's with approvers
  from `default`, and reviewer's with `director` from `step`

#### Scenario: A start that can't be recorded
- **WHEN** a performance's batch can't be written because the config version it names is gone
- **THEN** neither the performance's start nor the run's start is recorded

#### Scenario: The start of a flow's performance with inputs
- **WHEN** a person performs the flow `release`, which declares `pr`, a number, with `--input pr=12`
- **THEN** the performance's start holds the input `pr` as the number 12, typed

#### Scenario: An actor's performance has no inputs
- **WHEN** a person performs `tester`
- **THEN** the performance's start holds empty inputs
