## MODIFIED Requirements

### Requirement: Config's kinds are actors and runtimes
Config SHALL have four kinds, `actors`, `runtimes` (spec: runtimes), `flows` (spec: flows) and `sources` (spec:
sources). Any other top-level key SHALL be refused, naming the key and every kind. A change SHALL be checked against
every rule that spans the kinds, such as an actor naming a runtime that exists.

#### Scenario: A kind that doesn't exist
- **WHEN** a person sets `services.openai.endpoint`
- **THEN** it is refused, naming `services` and the kinds `actors`, `runtimes`, `flows` and `sources`

#### Scenario: Removing a runtime an actor uses
- **WHEN** config defines `runtimes.myhost`, `actors.tester.runtime` is `myhost`, and a person unsets
  `runtimes.myhost`
- **THEN** it is refused, naming `actors.tester.runtime`, and nothing is recorded

#### Scenario: A merge that removes a runtime an actor uses
- **WHEN** one branch unsets `runtimes.myhost` and another sets `actors.tester.runtime=myhost`, and they are merged
- **THEN** the merged config is a conflict, naming `actors.tester.runtime`

#### Scenario: A source's endpoint
- **WHEN** a person sets `sources.github.endpoint=https://ghe.example.com/api/v3`
- **THEN** one change is recorded, and the value is typed by the source schema
