## MODIFIED Requirements

### Requirement: Perform names an actor from config
`troupe perform <actor>` SHALL run the actor as config defines it, taking `--direction <text>` (optional),
`--rehearse`, and, for a flow, `--input <name>=<value>`, repeatable (spec: step-references), and no flag that names a
runner, options or an effect check. An actor that isn't in config SHALL be refused with `config.unknown-actor`,
naming the actors config has.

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

#### Scenario: A flow's inputs on the command line
- **WHEN** a person runs `troupe perform release --input pr=12`
- **THEN** the request carries the input `pr` as given, `12`, for troupe to parse by the flow's declaration
