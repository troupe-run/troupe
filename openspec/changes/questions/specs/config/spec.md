## MODIFIED Requirements

### Requirement: Config's kinds are actors and runtimes
Config SHALL have four kinds: `actors`, `runtimes` (spec: runtimes) and `flows` (spec: flows), each a map of named
entities, and `theatre`, one group of settings for the whole theatre. Any other top-level key SHALL be refused, naming
the key and the four kinds. A change SHALL be checked against every rule that spans the kinds, such as an actor naming
a runtime that exists.

#### Scenario: A kind that doesn't exist
- **WHEN** a person sets `services.openai.endpoint`
- **THEN** it is refused, naming `services` and the kinds `actors`, `runtimes`, `flows` and `theatre`

#### Scenario: Removing a runtime an actor uses
- **WHEN** config defines `runtimes.myhost`, `actors.tester.runtime` is `myhost`, and a person unsets
  `runtimes.myhost`
- **THEN** it is refused, naming `actors.tester.runtime`, and nothing is recorded

#### Scenario: A merge that removes a runtime an actor uses
- **WHEN** one branch unsets `runtimes.myhost` and another sets `actors.tester.runtime=myhost`, and they are merged
- **THEN** the merged config is a conflict, naming `actors.tester.runtime`

## ADDED Requirements

### Requirement: The theatre holds theatre-wide settings
`theatre` SHALL hold settings that apply across the theatre, as its schema
(`protocol/schemas/config/theatre.schema.json`) describes. Where a step or an actor can also set a setting, the
theatre's value SHALL be the default they override, and the built-in default SHALL apply when none of them sets it.
`theatre` names no entity, so it SHALL NOT be renamed.

#### Scenario: Setting the theatre's role for questions
- **WHEN** a person runs `troupe config set theatre.questions.to=director`
- **THEN** config's `theatre.questions.to` is `director`, recorded as one change like any other

#### Scenario: Unsetting it
- **WHEN** the theatre sets `questions.to`, and a person runs `troupe config unset theatre.questions.to`
- **THEN** config's theatre has no settings, and questions go to the built-in default

#### Scenario: Two branches set it
- **WHEN** two branches each set `theatre.questions.to` to `director`, and they are merged
- **THEN** the merged config holds `director`, with no conflict

### Requirement: The theatre's first setting is the role questions go to
The theatre's first setting SHALL be `questions.to`, the role a question goes to (spec: questions), whose only valid
value in 0.6.0 SHALL be `director`. A field the theatre's schema doesn't describe, or a value it refuses, SHALL be
refused, naming the path and what's valid, and nothing SHALL be recorded.

#### Scenario: A role that can't be asked
- **WHEN** a person runs `troupe config set theatre.questions.to=reviewer`
- **THEN** it is refused, naming `theatre.questions.to` and `director`, and nothing is recorded

#### Scenario: A setting the theatre doesn't have
- **WHEN** a person runs `troupe config set theatre.colour=blue`
- **THEN** it is refused, naming `theatre.colour`, and nothing is recorded
