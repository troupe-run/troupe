## REMOVED Requirements

### Requirement: An agent's question can only be for director
**Reason**: Roles are declared in config now, and an agent may ask any of them (#148 question 5).
**Migration**: Replaced by "An agent's question can be for any declared role". A call with `to: director`, or with no
`to`, behaves as before.

## ADDED Requirements

### Requirement: An agent's question can be for any declared role
An agent's `ask` call MAY name in `to` any role the theatre declares, as the performance's config declares them,
whether or not anyone holds it. There SHALL be no list of the roles an agent may ask. A call whose `to` names a role
that isn't declared SHALL be an error result naming `to` and every declared role, so the agent can ask again, and
nothing SHALL be paused.

#### Scenario: Asking QA
- **WHEN** config declares `qa` with "Checks behaviour before release", and writer calls `ask` with `to: qa`
- **THEN** writer's run records a pause whose cue holds that question for `qa`, with source `call`

#### Scenario: Asking a role nobody holds
- **WHEN** config declares `ops` and nobody holds it, and an agent calls `ask` with `to: ops`
- **THEN** the run pauses on the question for `ops`

#### Scenario: Asking a role that isn't declared
- **WHEN** config declares `director` and `qa`, and an agent calls `ask` with `to: reviewer`
- **THEN** the call's result is an error naming `to`, `director` and `qa`, and nothing is paused

#### Scenario: Asking again after the error
- **WHEN** an agent's `ask` call with `to: reviewer` was an error, and its next call has `to: qa`
- **THEN** the run pauses on the second call, for `qa`

### Requirement: The ask tool tells the agent what each role is for
The `ask` tool an agent is offered SHALL list every declared role with its description, as the performance's config
declares them, `director`'s built-in description included unless config overrides it, and SHALL say that `to` names
one of them and what a question goes to when it doesn't.

#### Scenario: Two roles declared
- **WHEN** config declares `qa` with "Checks behaviour before release", and an agent is offered `ask`
- **THEN** the tool's description lists `director` with its built-in description and `qa: Checks behaviour before
  release`

#### Scenario: director's description overridden
- **WHEN** config sets `roles.director.description` to "Signs off each release", and an agent is offered `ask`
- **THEN** the tool's description lists `director: Signs off each release`

#### Scenario: A role declared after the performance started
- **WHEN** a performance started with only `director` declared, and a person declares `qa` before its agent's run
  resumes
- **THEN** the resumed run's `ask` lists only `director`, as config was at the performance's start

## MODIFIED Requirements

### Requirement: An agent's question goes to a role through the call and config's layers
An agent's question's role SHALL be its call's `to`, else its actor's `questions.to`, else the theatre's
`questions.to`, else `director`, read from config as it was at the performance's start. Each of them SHALL name a
declared role. The recorded question SHALL carry the source: `call`, `actor`, `theatre` or `default`.

#### Scenario: Nothing set anywhere
- **WHEN** an agent's call has no `to`, and neither its actor nor the theatre sets `questions.to`
- **THEN** the question is recorded for `director`, with source `default`

#### Scenario: The actor's role
- **WHEN** an agent's call has no `to`, and its actor sets `questions.to` to `director`
- **THEN** the question is recorded for `director`, with source `actor`

#### Scenario: The actor's declared role
- **WHEN** config declares `qa`, an agent's call has no `to`, and its actor sets `questions.to` to `qa`
- **THEN** the question is recorded for `qa`, with source `actor`

#### Scenario: The call's role
- **WHEN** an agent's call has `to: director`
- **THEN** the question is recorded for `director`, with source `call`
