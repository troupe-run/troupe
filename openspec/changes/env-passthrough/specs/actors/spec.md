## ADDED Requirements

### Requirement: An actor names the variables its runs pass through
An actor MAY have `env`, a list of at most 64 environment variable names, each unique, that its runs pass from
`perform`'s environment to its runner and so to the runner's tools (spec: run-runtime). Absent means the actor sets no
list; `[]` sets an empty one. A name SHALL match `^[A-Za-z_][A-Za-z0-9_]{0,127}$`, and any other SHALL be refused when
it's set, naming the path, as for every value the actor schema refuses. It SHALL hold names only, never values.

#### Scenario: An actor that passes its virtualenv and a token
- **WHEN** a person runs `troupe config set 'actors.tester.env=["VIRTUAL_ENV","GITHUB_TOKEN"]'`
- **THEN** it is recorded, and `tester`'s actor config has `env` `VIRTUAL_ENV`, `GITHUB_TOKEN`

#### Scenario: A malformed name
- **WHEN** a person sets `actors.tester.env` to `["GITHUB-TOKEN"]`
- **THEN** it is refused with `config.invalid`, naming the path
- **AND** nothing is recorded

#### Scenario: A value rather than a name
- **WHEN** a person sets `actors.tester.env` to `["GITHUB_TOKEN=abc123"]`
- **THEN** it is refused with `config.invalid`, naming the path, and repeating no part of the refused value

### Requirement: An actor's env item may say whether its value is masked
An item of an actor's `env` MAY be `{name, mask}`, both required and nothing else, instead of a name. `mask: false`
SHALL pass that variable's value unmasked (spec: run-runtime); `mask: true` SHALL be the same as the name alone.

#### Scenario: A name listed with mask: false
- **WHEN** a person sets `actors.tester.env` to `[{"name": "CI", "mask": false}, "GITHUB_TOKEN"]`
- **THEN** it is recorded, and `tester`'s actor config has `env` with `CI` listed with `mask: false`, and
  `GITHUB_TOKEN`

#### Scenario: An item with a value
- **WHEN** a person sets `actors.tester.env` to `[{"name": "CI", "mask": false, "value": "s3cret-value"}]`
- **THEN** it is refused with `config.invalid`, naming the path, and repeating no part of the refused value
