## RENAMED Requirements

- FROM: `### Requirement: Only a whole actor, runtime or flow can be renamed`
- TO: `### Requirement: Only a whole actor, runtime, flow or role can be renamed`

## MODIFIED Requirements

### Requirement: Only a whole actor, runtime, flow or role can be renamed
`config mv` SHALL be refused, recording nothing, with `config.move-not-entity`, when either path isn't
`actors.<name>`, `runtimes.<name>`, `flows.<name>` or `roles.<name>`, or the two paths are of different kinds. The
new name SHALL be checked like any name of its kind, and a flow's new name SHALL NOT be an actor's, or an actor's a
flow's.

#### Scenario: A value path
- **WHEN** a person runs `troupe config mv actors.tester.runner actors.tester.model`
- **THEN** it is refused with `config.move-not-entity`, saying only a whole actor, runtime, flow or role can be
  renamed

#### Scenario: Across kinds
- **WHEN** a person runs `troupe config mv actors.tester runtimes.tester`
- **THEN** it is refused with `config.move-not-entity`, saying a rename keeps its kind

#### Scenario: An invalid new name
- **WHEN** a person runs `troupe config mv actors.tester actors.Q_A`
- **THEN** it is refused, naming the rule for an actor's name, and nothing is recorded

#### Scenario: Renaming a flow
- **WHEN** a person runs `troupe config mv flows.review flows.check`
- **THEN** one change renames the flow, and `.troupe/flows/check.yaml` replaces `review.yaml`

#### Scenario: Renaming a role
- **WHEN** config declares `qa`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change renames the role, config declares `quality` with `qa`'s description and no `qa`, and
  `.troupe/roles/quality.yaml` replaces `qa.yaml`

#### Scenario: A role's description set on a branch that didn't rename it
- **WHEN** one branch renames `roles.qa` to `roles.quality`, another sets `roles.qa.description`, and they are merged
- **THEN** config holds that description at `roles.quality.description`, has no `roles.qa`, and has no conflict

#### Scenario: Renaming a role to troupe
- **WHEN** a person runs `troupe config mv roles.qa roles.troupe`
- **THEN** it is refused, naming `roles.troupe` as reserved, and nothing is recorded

## ADDED Requirements

### Requirement: The built-in director's name is never renamed to or from
`config mv` SHALL be refused, recording nothing, with `config.move-built-in` when either name is `director`, since
`roles.director` in config holds an override of the built-in role's description, not a role of its own.

#### Scenario: Renaming director's override
- **WHEN** config sets `roles.director.description`, and a person runs `troupe config mv roles.director roles.lead`
- **THEN** it is refused with `config.move-built-in`, naming `director` as troupe's built-in role

#### Scenario: Renaming onto director
- **WHEN** a person runs `troupe config mv roles.qa roles.director`
- **THEN** it is refused with `config.move-built-in`
