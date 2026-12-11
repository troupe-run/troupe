## ADDED Requirements

### Requirement: The theatre names the variables every actor passes through by default
The theatre's settings MAY have `env`, a list of environment variable names in the form an actor's `env` takes
(spec: actors). It SHALL be the pass-through list of every actor that sets none of its own (spec: run-runtime), and
SHALL be refused when malformed, naming the path, as for every value the theatre schema refuses. It SHALL hold names
only, never values.

#### Scenario: A theatre-wide list
- **WHEN** a person runs `troupe config set 'theatre.env=["GITHUB_TOKEN"]'`
- **THEN** it is recorded, and `.troupe/theatre.yaml` holds `env` with `GITHUB_TOKEN`

#### Scenario: A malformed name in the theatre's list
- **WHEN** a person sets `theatre.env` to `["1PASSWORD"]`
- **THEN** it is refused with `config.invalid`, naming the path
- **AND** nothing is recorded
