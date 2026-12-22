## ADDED Requirements

### Requirement: Actors, roles and flows share one set of names
An actor, a role and a flow SHALL NOT share a name, so a name a step or `troupe perform` gives means one of them.
The built-in role `director` SHALL count as a role named `director` whether or not config declares it. Setting one
with another's name SHALL be refused with `config.invalid`, naming both and the `troupe config mv` that renames the
one set, and a merge that leaves both SHALL be a conflict. A clash with `director` SHALL be fixed by renaming the
actor or flow.

#### Scenario: A role named like an actor
- **WHEN** config has the actor `qa` and a person runs `troupe config set roles.qa.description="Checks behaviour"`
- **THEN** it is refused, naming `roles.qa` and the actor `qa`, with the fix `troupe config mv roles.qa
  roles.<name>`, and nothing is recorded

#### Scenario: An actor named like a role
- **WHEN** config declares the role `qa` and a person sets the actor `qa`
- **THEN** it is refused, naming the role `qa` and the actor `qa`, and nothing is recorded

#### Scenario: A flow named like a role
- **WHEN** config declares the role `editor` and a person sets the flow `editor`
- **THEN** it is refused, naming the role `editor` and the flow `editor`, and nothing is recorded

#### Scenario: A flow named like an actor
- **WHEN** config has the actor `review` and a person sets the flow `review`
- **THEN** it is refused, naming the actor `review`, and nothing is recorded

#### Scenario: An actor named like the built-in role
- **WHEN** config declares no roles and a person sets the actor `director`
- **THEN** it is refused, naming the built-in role `director`, with the fix `troupe config mv actors.director
  actors.<name>`, and nothing is recorded

#### Scenario: Two branches take one name
- **WHEN** one branch sets the actor `qa`, another declares the role `qa`, and they are merged
- **THEN** config has a conflict between the two changes, naming the shared-names rule

#### Scenario: Config that already shares a name
- **WHEN** config recorded before this rule holds the actor `qa` and the role `qa`, and a person sets any other value
- **THEN** it is refused with `config.invalid`, naming `qa`'s clash and the rename that fixes it, and nothing is
  recorded

#### Scenario: Performing a name config holds twice
- **WHEN** config recorded before this rule holds the actor `review` and the flow `review`, and a person runs
  `troupe perform review`
- **THEN** it is refused with `config.invalid`, naming both and the rename that fixes it, and no performance or run is
  recorded

### Requirement: Some names are reserved
`troupe`, `discard` and `stop` SHALL be reserved: `troupe` is troupe's own automatic approver, and `discard` and
`stop` are the built-in ends a flow's step can go to. No actor, role or flow SHALL take one. Setting one SHALL be
refused with `config.invalid`, recording nothing, naming the path and saying what the name is reserved for; a
reserved name from inside a value SHALL be named by the group it's in. Every name check SHALL use the one set.

#### Scenario: Declaring the role troupe
- **WHEN** a person runs `troupe config set roles.troupe.description="Automatic checks"`
- **THEN** it is refused, naming `roles.troupe` and troupe's automatic approver, and nothing is recorded

#### Scenario: A reserved name from inside a value
- **WHEN** a person sets `roles` from a file holding a role named `troupe`
- **THEN** it is refused, naming `roles` and saying it holds the reserved `troupe`, and nothing is recorded

#### Scenario: An actor named for a built-in end
- **WHEN** a person sets the actor `discard`
- **THEN** it is refused, naming `actors.discard` and saying `discard` is a built-in end of a flow, and nothing is
  recorded

#### Scenario: A flow named stop
- **WHEN** a person sets the flow `stop`
- **THEN** it is refused, naming `flows.stop` and saying `stop` is a built-in end of a flow, and nothing is recorded

#### Scenario: An actor named troupe
- **WHEN** a person sets the actor `troupe`
- **THEN** it is refused, naming `actors.troupe` and troupe's automatic approver, and nothing is recorded

#### Scenario: Config that already holds a reserved name
- **WHEN** config recorded before this rule holds the actor `troupe`, and a person sets any other value
- **THEN** it is refused with `config.invalid`, naming `actors.troupe`, with the fix `troupe config mv actors.troupe
  actors.<name>`, and nothing is recorded

#### Scenario: Performing a reserved name
- **WHEN** config recorded before this rule holds the actor `stop`, and a person runs `troupe perform stop`
- **THEN** it is refused with `config.invalid`, naming `actors.stop` as reserved, and no performance or run is
  recorded
