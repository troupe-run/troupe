## MODIFIED Requirements

### Requirement: The theatre's first setting is the role questions go to
The theatre's first setting SHALL be `questions.to`, the role a question goes to (spec: questions), which SHALL name a
role the theatre declares (spec: roles), whether or not anyone holds it. A field the theatre's schema doesn't
describe, or a value it refuses, SHALL be refused, naming the path and what's valid, and nothing SHALL be recorded.

#### Scenario: A declared role
- **WHEN** config declares `qa`, and a person runs `troupe config set theatre.questions.to=qa`
- **THEN** config's `theatre.questions.to` is `qa`, recorded as one change like any other

#### Scenario: Declaring the role and naming it in one change
- **WHEN** config declares no `qa`, and a person runs `troupe config set roles.qa.description="Checks behaviour"
  theatre.questions.to=qa`
- **THEN** both are recorded in one change

#### Scenario: A role that can't be asked
- **WHEN** config declares only `director` and `qa`, and a person runs `troupe config set
  theatre.questions.to=reviewer`
- **THEN** it is refused, naming `theatre.questions.to` and the declared roles `director` and `qa`, without
  "reviewer", and nothing is recorded

#### Scenario: troupe isn't a role a question goes to
- **WHEN** a person runs `troupe config set theatre.questions.to=troupe`
- **THEN** it is refused, naming `theatre.questions.to` and the declared roles, and nothing is recorded

#### Scenario: A setting the theatre doesn't have
- **WHEN** a person runs `troupe config set theatre.colour=blue`
- **THEN** it is refused, naming `theatre.colour`, and nothing is recorded

### Requirement: An actor's question settings are checked when they're set
Setting an actor's `questions.to`, `questions.timeout` or `questions.onTimeout` SHALL be refused, recording nothing,
for a role the theatre doesn't declare, a timeout that isn't a duration longer than zero or `never`, an `onTimeout`
other than `recommendation` or `fail`, or a field `questions` doesn't have. The refusal SHALL name the path and what's
valid (for a role, every declared role), and never repeat the value. A declared role SHALL be accepted whether or not
anyone holds it.

#### Scenario: A declared role
- **WHEN** config declares `qa`, and a person runs `troupe config set actors.writer.questions.to=qa`
- **THEN** it is recorded, and writer's agent's questions go to `qa` when its call names no role

#### Scenario: A role that can't be asked
- **WHEN** a person runs `troupe config set actors.writer.questions.to=reviewer`, and config doesn't declare
  `reviewer`
- **THEN** it is refused, naming `actors.writer.questions.to` and the declared roles, without "reviewer", and nothing
  is recorded

#### Scenario: A timeout that isn't a duration
- **WHEN** a person runs `troupe config set actors.writer.questions.timeout=soon`
- **THEN** it is refused, naming `actors.writer.questions.timeout`, the duration form and `never`, without "soon"

#### Scenario: never on an actor
- **WHEN** a person runs `troupe config set actors.writer.questions.timeout=never`
- **THEN** config holds it, and writer's questions have no limit whatever the theatre sets

#### Scenario: A recommendation needs no check on an actor
- **WHEN** a person runs `troupe config set actors.writer.questions.onTimeout=recommendation`
- **THEN** config holds it, since an agent's question always brings a recommendation
