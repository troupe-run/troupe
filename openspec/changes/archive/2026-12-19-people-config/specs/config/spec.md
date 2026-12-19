## MODIFIED Requirements

### Requirement: Config's kinds are actors and runtimes
Config SHALL have seven kinds: `actors`, `runtimes`, `flows`, `sources`, `roles` and `people`, each a map of named
entities with a spec of its name, and `theatre`, one group of settings for the whole theatre. Any other top-level key
SHALL be refused, naming it and every kind. A change SHALL be checked against every rule spanning kinds, such as an
actor naming a runtime that exists.

#### Scenario: A kind that doesn't exist
- **WHEN** a person sets `services.openai.endpoint`
- **THEN** it is refused, naming `services` and the seven kinds

#### Scenario: Removing a runtime an actor uses
- **WHEN** config defines `runtimes.myhost`, `actors.tester.runtime` is `myhost`, and a person unsets
  `runtimes.myhost`
- **THEN** it is refused, naming `actors.tester.runtime`, and nothing is recorded

#### Scenario: A merge that removes a runtime an actor uses
- **WHEN** one branch unsets `runtimes.myhost` and another sets `actors.tester.runtime=myhost`, and they are merged
- **THEN** the merged config is a conflict, naming `actors.tester.runtime`
