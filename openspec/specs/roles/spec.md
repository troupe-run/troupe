# roles Specification

## Purpose

Capability: `cap:roles`, `cap:config`

Declares a theatre's roles in config, each with a description of what it's for in this theatre, keeps `director`
built in and `troupe` reserved, and gives every other kind one set of declared roles to check a role's name against.

## Requirements

### Requirement: A role is declared in config with a description
A role SHALL be declared as `roles.<name>` in the theatre's config, holding `description`, a text saying what the
role is for in this theatre. A role's name SHALL follow the rule for every entity's name: lowercase letters, digits
and `-`, starting with a letter, at most 64. Declaring a role SHALL be one change, recorded like any other.

#### Scenario: Declaring a role
- **WHEN** a person runs `troupe config set roles.qa.description="Checks behaviour before release"`
- **THEN** one change is recorded, and config's roles include `qa` with that description

#### Scenario: A role's name that isn't one
- **WHEN** a person runs `troupe config set roles.Q_A.description="Checks behaviour"`
- **THEN** it is refused, naming `roles.Q_A` and the rule for a name, and nothing is recorded

### Requirement: A role without a description is refused
A role SHALL have a description with at least one character that isn't white space. A change that would leave a
role in config without one SHALL be refused, recording nothing, naming the role's `description` path and saying a
role needs a description of what it's for.

#### Scenario: A role with no description
- **WHEN** a person sets `roles.qa` to `{"summary": "Checks behaviour"}` with `--json`
- **THEN** it is refused, naming `roles.qa` as holding a field the role schema doesn't define, without repeating it
- **AND** among its problems, `roles.qa.description` is named as needing a description of what the role is for
- **AND** nothing is recorded

#### Scenario: A blank description
- **WHEN** a person runs `troupe config set 'roles.qa.description=   '`
- **THEN** it is refused, naming `roles.qa.description` and saying a role needs a description of what it's for,
  and nothing is recorded

#### Scenario: A hand-written role file with no description
- **WHEN** `.troupe/roles/qa.yaml` holds only its schema lines and `summary: Checks behaviour`, and a person runs
  `troupe sync`
- **THEN** it is refused, naming `.troupe/roles/qa.yaml` and `roles.qa.description`, and nothing is recorded

### Requirement: A role's shape doesn't say who can hold it
A role SHALL hold only its description. Nothing in a role SHALL say whether a person or an agent may hold it, so
that letting agents hold roles later is an addition, not a change to roles.

#### Scenario: A field saying who holds it
- **WHEN** a person runs `troupe config set --json roles.qa.holders='["sam"]'`
- **THEN** it is refused, naming `roles.qa.holders` and saying a role has no such field, and nothing is recorded

### Requirement: director is built in
`director` SHALL always be declared, with a built-in description, whether or not config sets anything under it.
`roles.director.description` in config SHALL override the built-in description, and unsetting it SHALL bring the
built-in description back. `director` SHALL stay the default role for questions and approvers, as before roles were
declared.

#### Scenario: No roles in config
- **WHEN** config has no `roles`
- **THEN** the declared roles are `director` alone, with its built-in description

#### Scenario: Overriding director's description
- **WHEN** a person runs `troupe config set roles.director.description="Signs off each release"`
- **THEN** `director` is declared with that description, and `.troupe/roles/director.yaml` holds it

#### Scenario: Unsetting the override
- **WHEN** config overrides director's description, and a person runs `troupe config unset roles.director`
- **THEN** `director` is still declared, with its built-in description, and there's no `.troupe/roles/director.yaml`

### Requirement: troupe is reserved
A role named `troupe` SHALL be refused, recording nothing, naming `roles.troupe` and saying `troupe` is troupe's own
automatic approver, never a role config declares.

#### Scenario: Declaring troupe
- **WHEN** a person runs `troupe config set roles.troupe.description="Automatic checks"`
- **THEN** it is refused, naming `roles.troupe` and troupe's automatic approver, and nothing is recorded

#### Scenario: troupe from inside a value
- **WHEN** a person sets `roles` from a file holding a role named `troupe`
- **THEN** it is refused, naming `roles` and saying it holds the reserved `troupe`, and nothing is recorded

### Requirement: The declared roles are director and every role config declares
The roles a theatre declares SHALL be `director` and every role in config's `roles`, each with its name and the
description it has: config's when config sets one, else the built-in's. They SHALL be the one set every rule that
names a role checks against.

#### Scenario: A declared role beside director
- **WHEN** config declares `qa`
- **THEN** the declared roles are `director`, with its built-in description, and `qa`, with config's description

#### Scenario: A merge that declares a role on each branch
- **WHEN** one branch declares `qa` and another declares `ops`, and they are merged
- **THEN** the declared roles are `director`, `ops` and `qa`, with no conflict
