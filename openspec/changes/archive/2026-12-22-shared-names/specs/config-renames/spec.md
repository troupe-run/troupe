## MODIFIED Requirements

### Requirement: Only a whole actor, runtime, flow, role or person can be renamed
`config mv` SHALL be refused, recording nothing, with `config.move-not-entity`, when either path isn't
`actors.<name>`, `runtimes.<name>`, `flows.<name>`, `roles.<name>` or `people.<handle>`, or the two paths are of
different kinds. The new name SHALL be checked like any name of its kind: it SHALL NOT be reserved, or be the name
of an actor, role or flow, the built-in `director` included (spec: config, "Actors, roles and flows share one set of
names", "Some names are reserved").

#### Scenario: A value path
- **WHEN** a person runs `troupe config mv actors.tester.runner actors.tester.model`
- **THEN** it is refused with `config.move-not-entity`, saying only a whole actor, runtime, flow, role or person can
  be renamed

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

#### Scenario: Renaming a person
- **WHEN** config declares the person `ada`, and a person runs `troupe config mv people.ada people.ada-l`
- **THEN** one change renames the person, config holds `ada`'s emails and roles under `people.ada-l` and has no
  `people.ada`, and `.troupe/people/ada-l.yaml` replaces `ada.yaml`

#### Scenario: A person's emails set on a branch that didn't rename them
- **WHEN** one branch renames `people.ada` to `people.ada-l`, another sets `people.ada.emails`, and they are merged
- **THEN** config holds those emails at `people.ada-l.emails`, has no `people.ada`, and has no conflict

#### Scenario: Renaming an actor to a role's name
- **WHEN** config declares the role `qa`, and a person runs `troupe config mv actors.tester actors.qa`
- **THEN** it is refused, naming the role `qa` and the actor `qa`, and nothing is recorded

#### Scenario: Renaming a flow to a reserved name
- **WHEN** a person runs `troupe config mv flows.review flows.discard`
- **THEN** it is refused, naming `flows.discard` as reserved, and nothing is recorded

#### Scenario: Renaming an actor to director
- **WHEN** a person runs `troupe config mv actors.lead actors.director`
- **THEN** it is refused, naming the built-in role `director`, and nothing is recorded
