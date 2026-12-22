## MODIFIED Requirements

### Requirement: Some names are reserved
`troupe`, `land`, `discard` and `stop` SHALL be reserved: `troupe` is troupe itself, as its landing check is recorded, and `land`,
`discard` and `stop` are the built-in ends a flow's step can go to. No actor, role, flow or step SHALL take one.
Setting one SHALL be refused with `config.invalid`, recording nothing, naming the path and saying what the name is
reserved for; a reserved name from inside a value SHALL be named by the group it's in. Every name check SHALL use the
one set.

#### Scenario: Declaring the role troupe
- **WHEN** a person runs `troupe config set roles.troupe.description="Automatic checks"`
- **THEN** it is refused, naming `roles.troupe` and troupe itself, as its landing check is recorded, and nothing is recorded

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

#### Scenario: A role named land
- **WHEN** a person sets the role `land`
- **THEN** it is refused, naming `roles.land` and saying `land` is a built-in end of a flow, which lands the work, and
  nothing is recorded

#### Scenario: An actor named troupe
- **WHEN** a person sets the actor `troupe`
- **THEN** it is refused, naming `actors.troupe` and troupe itself, as its landing check is recorded, and nothing is recorded

#### Scenario: Config that already holds a reserved name
- **WHEN** config recorded before this rule holds the actor `troupe`, and a person sets any other value
- **THEN** it is refused with `config.invalid`, naming `actors.troupe`, with the fix `troupe config mv actors.troupe
  actors.<name>`, and nothing is recorded

#### Scenario: Performing a reserved name
- **WHEN** config recorded before this rule holds the actor `stop`, and a person runs `troupe perform stop`
- **THEN** it is refused with `config.invalid`, naming `actors.stop` as reserved, and no performance or run is
  recorded
