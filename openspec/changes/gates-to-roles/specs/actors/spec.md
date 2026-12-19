## REMOVED Requirements

### Requirement: An actor's approvers are an ordered list of roles
**Reason**: Approvers now name any declared role, not only `troupe` and `director`; its scenario "A role that doesn't
exist yet" no longer holds as written. Replaced by "An actor's approvers name troupe and declared roles".
**Migration**: None for config: every list accepted before is still accepted.

### Requirement: An approvers list always ends with a person
**Reason**: The rule is "a role other than troupe", never "a role a person holds", since roles are kind-agnostic.
Replaced by "An approvers list ends in a role other than troupe".
**Migration**: None for config: every list accepted before is still accepted.

## ADDED Requirements

### Requirement: An actor's approvers name troupe and declared roles
An actor MAY have `approvers`, a list of role names, tried in order at its runs' gate (spec: gates). When it's absent,
its runs SHALL use the built-in default, `[troupe, director]`. A name SHALL be `troupe`, troupe's own automatic
approver, or a role the theatre declares (spec: roles), whether or not anyone holds it. Any other name SHALL be
refused when config is set or swept, recording nothing, naming the path, the name, and the declared roles.

#### Scenario: No approvers set
- **WHEN** an actor has no `approvers`
- **THEN** its runs' approvers are `troupe`, then `director`

#### Scenario: An actor whose runs wait for a role
- **WHEN** a person runs `troupe config set 'actors.tester.approvers=["director"]'`
- **THEN** it is recorded, and `tester`'s actor config has approvers `director`

#### Scenario: A declared role
- **WHEN** config declares `qa`, and a person runs `troupe config set 'actors.tester.approvers=["troupe","qa"]'`
- **THEN** it is recorded, and `tester`'s actor config has approvers `troupe`, `qa`

#### Scenario: A declared role nobody holds
- **WHEN** config declares `qa`, no one holds it, and a person sets `actors.tester.approvers` to `["qa"]`
- **THEN** it is recorded

#### Scenario: A role that isn't declared
- **WHEN** config declares `qa` and no `reviewer`, and a person sets `actors.tester.approvers` to `["reviewer"]`
- **THEN** it is refused with `config.invalid`, naming `actors.tester.approvers`, `reviewer`, and the declared roles
  `director` and `qa`
- **AND** nothing is recorded

#### Scenario: Removing a role an actor names
- **WHEN** config declares `qa`, `tester`'s approvers are `[troupe, qa]`, and a person runs
  `troupe config unset roles.qa`
- **THEN** it is refused, naming `actors.tester.approvers` and `qa`, and nothing is recorded

### Requirement: An approvers list ends in a role other than troupe
An approvers list SHALL end in a role other than `troupe`, so that a gate troupe can't pass by itself always reaches a
role that's cued, and `troupe` SHALL come only first. An empty list, and a list naming a role twice, SHALL be
refused. Each refusal SHALL name the path and say what a valid list is. No rule SHALL depend on whether a role is
held, or on who or what may hold it.

#### Scenario: troupe alone
- **WHEN** a person sets `actors.tester.approvers` to `["troupe"]`
- **THEN** it is refused with `config.invalid`, saying the last approver must be a role other than `troupe`, such as
  `director`

#### Scenario: troupe after another role
- **WHEN** a person sets `actors.tester.approvers` to `["director", "troupe"]`
- **THEN** it is refused, saying `troupe` can come only first

#### Scenario: An empty list
- **WHEN** a person sets `actors.tester.approvers` to `[]`
- **THEN** it is refused, saying a list needs a role other than `troupe`, and that unsetting it gives the default

#### Scenario: A role twice
- **WHEN** a person sets `actors.tester.approvers` to `["director", "director"]`
- **THEN** it is refused, naming `director`

#### Scenario: A hand edit to the same
- **WHEN** a person writes `approvers: [troupe]` into `.troupe/actors/tester.yaml` and runs any command that uses
  config
- **THEN** the sweep refuses the file, naming it and the rule, and nothing is recorded

### Requirement: An approvers list names one role other than troupe
An approvers list SHALL name at most one role other than `troupe`, since a gate can't yet pass on from a role it has
cued. A list naming more SHALL be refused when config is set or swept, recording nothing, saying that only one role
after `troupe` can be reached until approvals can time out, and giving the list that keeps its first role other than
`troupe`. The refusal SHALL NOT name an issue.

#### Scenario: Two roles after troupe
- **WHEN** config declares `qa`, and a person sets `actors.tester.approvers` to `["troupe", "qa", "director"]`
- **THEN** it is refused with `config.invalid`, naming `actors.tester.approvers` and saying "only one role after
  troupe can be reached until approvals can time out: use [troupe, qa]"
- **AND** nothing is recorded

#### Scenario: Two roles and no troupe
- **WHEN** config declares `qa`, and a person sets `actors.tester.approvers` to `["qa", "director"]`
- **THEN** it is refused, saying only one role can be reached until approvals can time out, and to use `[qa]`

#### Scenario: A flow step's approvers
- **WHEN** config declares `qa`, and a flow's step sets `approvers: [troupe, qa, director]`
- **THEN** it is refused by the same rule, naming the step

### Requirement: An approver's name has a role's shape
Each name in `approvers` SHALL have a role's shape (spec: roles, "A role is declared in config with a description").
One that doesn't SHALL be refused for its shape, naming the path, and repeating no part of the refused value.

#### Scenario: A name that isn't a role's name
- **WHEN** a person sets `actors.tester.approvers` to `["Q A"]`
- **THEN** it is refused with `config.invalid`, naming `actors.tester.approvers`, without repeating `Q A`
