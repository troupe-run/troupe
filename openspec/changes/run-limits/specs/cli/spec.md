## MODIFIED Requirements

### Requirement: Perform names an actor from config
`troupe perform <actor>` SHALL run the actor as config defines it, taking `--direction <text>` (optional),
`--timeout <duration>` (optional) and `--rehearse`, and no flag that names a runner, options or an effect check. An
actor that isn't in config SHALL be refused with `config.unknown-actor`, naming the actors config has.

#### Scenario: Perform from config
- **WHEN** config defines `tester` with the scripted runner, a script and `expect: ["out/hello.txt"]`, and a person
  runs `troupe perform tester --direction "write the hello file"`
- **THEN** the run uses that runner, script and effect check, with that direction

#### Scenario: An interim flag
- **WHEN** a person runs `troupe perform tester --runner scripted`
- **THEN** it exits with the usage-error code, naming `--runner` as unknown

#### Scenario: An actor that isn't configured
- **WHEN** a person runs `troupe perform nobody`
- **THEN** it fails with `config.unknown-actor`, naming the actors config has

## ADDED Requirements

### Requirement: Perform's timeout is a parameter of the command
`troupe perform --timeout <duration>` SHALL set the run timeout of every actor run the performance starts, as the
nearest layer, with source `flag`. It SHALL be passed to the core as given and checked there. A value that isn't a
duration longer than zero SHALL fail with `performance.timeout-refused`, naming `--timeout` and the duration form,
before anything is recorded.

#### Scenario: A longer run
- **WHEN** a person runs `troupe perform coder --timeout 3h`
- **THEN** coder's run is cancelled as timed out only after three hours, and records its run timeout with source
  `flag`

#### Scenario: A timeout that isn't a duration
- **WHEN** a person runs `troupe perform coder --timeout 3hours`
- **THEN** it fails with `performance.timeout-refused`, naming `--timeout` and the duration form, such as `90s`,
  `10m`, `1h30m`
- **AND** no performance and no run is recorded

#### Scenario: Rehearsing with a timeout
- **WHEN** a person runs `troupe perform coder --timeout 0s --rehearse`
- **THEN** the rehearsal fails with `performance.timeout-refused`
