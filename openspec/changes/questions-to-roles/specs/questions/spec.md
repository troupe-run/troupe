## MODIFIED Requirements

### Requirement: A question goes to a role through config's layers
A question's role SHALL be resolved when it's asked, from the `ask` step's `with.to`, else the theatre's
`questions.to`, else the built-in default `director`, using config as it was at the performance's start. The recorded
question SHALL carry the role and its source: `step`, `theatre` or `default`. A `to` SHALL name a declared role (spec:
roles), held or not; one that doesn't SHALL be refused when the flow is set or swept, naming `with.to` and the declared
roles.

#### Scenario: No role anywhere
- **WHEN** an `ask` step has no `to` and the theatre sets no `questions.to`
- **THEN** its question is recorded for `director`, with source `default`

#### Scenario: The theatre's role
- **WHEN** the theatre sets `questions.to` to `director`, and an `ask` step has no `to`
- **THEN** its question is recorded for `director`, with source `theatre`

#### Scenario: The step's role
- **WHEN** an `ask` step has `to: director`
- **THEN** its question is recorded for `director`, with source `step`

#### Scenario: A declared role nobody holds
- **WHEN** config declares `qa` and nobody holds it, and an `ask` step has `to: qa`
- **THEN** the flow is recorded, and its question is recorded for `qa`, with source `step`

#### Scenario: A role that can't be asked
- **WHEN** config declares only `director` and `qa`, and a person sets a flow whose `ask` step has `to: reviewer`
- **THEN** it is refused, naming the step's `with.to` and the declared roles `director` and `qa`, without "reviewer",
  and nothing is recorded

#### Scenario: A hand-edited flow naming a role that isn't declared
- **WHEN** a person edits `.troupe/flows/review.yaml` so an `ask` step has `to: reviewer`, and runs `troupe sync`
- **THEN** it is refused, naming the file, the step's `with.to` and the declared roles, and nothing is recorded

#### Scenario: The theatre's role edited while a question waits
- **WHEN** a flow started with no theatre `questions.to`, and a person sets one before its `ask` step starts on
  resume
- **THEN** the question is recorded with source `default`, as config was at the performance's start

## ADDED Requirements

### Requirement: A role a question's to names can't be removed
A change that would remove a declared role while a `to` in config still names it (an `ask` step's `with.to`, an
actor's or the theatre's `questions.to`) SHALL be refused, recording nothing, naming each path that names the role and
saying to point it at another role, or unset it, first. Removing a role nobody's `to` names SHALL be recorded as
before.

#### Scenario: Unsetting a role an actor asks
- **WHEN** `actors.writer.questions.to` is `qa`, and a person runs `troupe config unset roles.qa`
- **THEN** it is refused, naming `actors.writer.questions.to`, and `qa` is still declared

#### Scenario: Unsetting a role nothing names
- **WHEN** config declares `qa` and no `to` names it, and a person runs `troupe config unset roles.qa`
- **THEN** it is recorded, and the declared roles are `director` alone
