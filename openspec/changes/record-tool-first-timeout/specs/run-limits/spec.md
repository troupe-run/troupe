## MODIFIED Requirements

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

#### Scenario: A flow whose first step is a tool
- **WHEN** a person runs `troupe perform release --timeout 3h`, release's first step is a `wait` and its second is
  the actor coder, and the performance is resumed once the wait is due
- **THEN** the performance's start records the timeout, and coder's run records its run timeout as 10800 seconds
  with source `flag`
