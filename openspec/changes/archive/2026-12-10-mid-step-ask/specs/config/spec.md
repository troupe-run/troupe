## ADDED Requirements

### Requirement: An actor's question settings are checked when they're set
Setting an actor's `questions.to`, `questions.timeout` or `questions.onTimeout` SHALL be refused, recording nothing,
for a role other than `director`, a timeout that isn't a duration longer than zero or `never`, an `onTimeout` other
than `recommendation` or `fail`, or a field `questions` doesn't have. The refusal SHALL name the path and what's
valid, and never repeat the value.

#### Scenario: A role that can't be asked
- **WHEN** a person runs `troupe config set actors.writer.questions.to=reviewer`
- **THEN** it is refused, naming `actors.writer.questions.to` and `director`, and nothing is recorded

#### Scenario: A timeout that isn't a duration
- **WHEN** a person runs `troupe config set actors.writer.questions.timeout=soon`
- **THEN** it is refused, naming `actors.writer.questions.timeout`, the duration form and `never`, without "soon"

#### Scenario: never on an actor
- **WHEN** a person runs `troupe config set actors.writer.questions.timeout=never`
- **THEN** config holds it, and writer's questions have no limit whatever the theatre sets

#### Scenario: A recommendation needs no check on an actor
- **WHEN** a person runs `troupe config set actors.writer.questions.onTimeout=recommendation`
- **THEN** config holds it, since an agent's question always brings a recommendation
