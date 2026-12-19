## ADDED Requirements

### Requirement: A human actor names the person it maps to
When people are configured, a `human` actor's lineage SHALL record `person` beside its ID and source: the handle of
the person whose emails hold the actor's ID (spec: people), or `none` when nobody's do. When no people are
configured, it SHALL record no `person`. An `agent`, `system` or `unknown` actor SHALL have no `person`, and lineage
that gives one a `person` SHALL be refused with `events.lineage-invalid`.

#### Scenario: A git email someone lists
- **WHEN** `ada` lists `ada@personal.dev`, and a person whose git `user.email` is `Ada@Personal.dev` runs
  `troupe config set` to change config
- **THEN** the change's lineage actor is the human `Ada@Personal.dev`, source `vcs`, with person `ada`

#### Scenario: An override's email
- **WHEN** `ada` lists `ada@example.com`, and `TROUPE_ACTOR` is `human:ada@example.com`
- **THEN** each event the command records names the person `ada` in its lineage actor

#### Scenario: An identity nobody lists
- **WHEN** people are configured, nobody lists `bob@example.com`, and a person whose git `user.email` is
  `bob@example.com` performs an actor
- **THEN** the performance runs, and its events' lineage actor is the human `bob@example.com` with person `none`

#### Scenario: An OS login
- **WHEN** people are configured, `ada` lists `ada@example.com`, and the identity is the OS login `ada`
- **THEN** the lineage actor is the human `ada`, source `os-login`, with person `none`

#### Scenario: No people configured
- **WHEN** config declares no people, and a person runs a command that records an event
- **THEN** its lineage actor has no `person`

#### Scenario: An approval names the person
- **WHEN** `ada` lists `ada@example.com`, and a person with that git `user.email` approves a run's cue
- **THEN** the acceptance's lineage actor and its approval's actor both name the person `ada`

#### Scenario: An agent's events
- **WHEN** people are configured, and an agent troupe runs records its run's events
- **THEN** their lineage actor is the agent, with no `person`

#### Scenario: An agent override
- **WHEN** people are configured, `ada` lists `ada@example.com`, and `TROUPE_ACTOR` is `agent:ada@example.com`
- **THEN** the lineage actor is the agent `ada@example.com`, with no `person`

#### Scenario: A person on an agent is refused
- **WHEN** an event is recorded with lineage whose `agent`, `system` or `unknown` actor has a `person`
- **THEN** recording fails with `events.lineage-invalid`, naming the actor, and nothing is written

#### Scenario: A malformed person is refused
- **WHEN** an event is recorded with lineage whose actor's `person` is `null`, names a handle that isn't a name, or is
  `none` with a handle
- **THEN** recording fails with `events.lineage-invalid`, and nothing is written

### Requirement: The person is the one config named when the event was recorded
The person a lineage actor names SHALL be worked out from config as it stood when the command resolved who is acting,
before the command's own changes. A later config change SHALL NOT change the person an earlier event records, and
status and logs SHALL show the recorded person, not the one config would map the identity to now.

#### Scenario: An email moved to another person
- **WHEN** `ada` lists `ada@example.com` and approves a run's cue, and then `ada@example.com` is moved from `ada` to
  `sam`
- **THEN** the acceptance's lineage still names the person `ada`, and `troupe status <run>` shows `ada`

#### Scenario: A person added after an event
- **WHEN** an unmatched `bob@example.com` performs an actor, and `bob` is then added with that email
- **THEN** the performance's events still name person `none`

#### Scenario: Adding yourself
- **WHEN** config declares no people, and a person whose git `user.email` is `ada@example.com` runs
  `troupe config set 'people.ada.emails=["ada@example.com"]'`
- **THEN** that change's lineage actor has no `person`, and the next command they run names the person `ada`
