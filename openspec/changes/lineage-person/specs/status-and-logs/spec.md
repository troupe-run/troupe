## ADDED Requirements

### Requirement: Status and logs name the person beside a human actor
Wherever `troupe status <run>` and `troupe logs <run>` show a human actor (who started the run, who answered or
approved at its gate, who answered its question, who resumed it), they SHALL follow its ID with the person its lineage
records: `ada@personal.dev (person ada)`, or `bob@example.com (no person)` for `none`. An actor whose lineage records
no person SHALL be shown by its ID alone, as before.

#### Scenario: Who started a run
- **WHEN** `ada` lists `ada@personal.dev`, a person with that git `user.email` performs an actor, and runs
  `troupe status <run>`
- **THEN** it shows `started by: ada@personal.dev (person ada)`

#### Scenario: An answer at a gate by an unmatched identity
- **WHEN** people are configured, nobody lists `bob@example.com`, and bob approves a run's cue
- **THEN** `troupe status <run>` shows the gate's step as approved by `bob@example.com (no person)`

#### Scenario: A question's answer in the logs
- **WHEN** `sam` lists `sam@example.com`, and a person with that identity answers a flow's question
- **THEN** `troupe logs <run>` shows the answer by `sam@example.com (person sam)`

#### Scenario: No people configured
- **WHEN** config declares no people, and ada approves a run's cue
- **THEN** `troupe status <run>` shows the step approved by `ada@example.com`, with nothing after it

#### Scenario: troupe acting by itself
- **WHEN** troupe approves a run's changes at a gate on the host `build-01`
- **THEN** status shows the step approved by `core@build-01`, with nothing after it
