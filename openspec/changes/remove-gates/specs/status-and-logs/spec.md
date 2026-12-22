## ADDED Requirements

### Requirement: Perform names the holders of the role it waits for
When `perform`, `answer` or `resume` stops at a question or at a landing conflict, its message SHALL name the role's
holders as status does: `waiting for an answer from qa (held by sam)`, and `the landing conflicts in NOTES.md, for
director (held by sam)`. Its result SHALL hold `waits`, the role it stopped for with its `holders` and `yours`, and
`you` as status's does. With no people configured, a stop for `director` SHALL be worded as before.

#### Scenario: Stopping at a question
- **WHEN** sam holds `qa`, and ada runs `troupe perform release`, whose step `sign-off` asks `qa`
- **THEN** standard output says `step sign-off (ask): waiting for an answer from qa (held by sam)`, and it exits 4

#### Scenario: Stopping at a landing conflict
- **WHEN** sam holds `director`, and ada performs a worktree actor whose changes conflict with ada's `NOTES.md`
- **THEN** perform says the landing conflicts in `NOTES.md`, for `director (held by sam)`, and it exits 4

#### Scenario: Nobody holds the role
- **WHEN** people are configured, nobody holds `qa`, and a flow stops at a question for `qa`
- **THEN** perform says `waiting for an answer from qa (nobody holds qa)`

#### Scenario: No people configured
- **WHEN** config declares no people, and a flow stops at a question for `director`
- **THEN** perform says `waiting for an answer from director`, as before

### Requirement: Status and logs follow a human actor with its person
Wherever `troupe status <run>` and `troupe logs <run>` show a human actor (who started the run, who settled its
landing conflict, who answered its question, who resumed it), they SHALL follow its ID with the person its lineage
records: `ada@personal.dev (person ada)`, or `bob@example.com (no person)` for `none`. An actor whose lineage records
no person SHALL be shown by its ID alone, as before.

#### Scenario: Who started a run
- **WHEN** `ada` lists `ada@personal.dev`, a person with that git `user.email` performs an actor, and runs
  `troupe status <run>`
- **THEN** it shows `started by: ada@personal.dev (person ada)`

#### Scenario: A landing conflict settled by an unmatched identity
- **WHEN** people are configured, nobody lists `bob@example.com`, and bob accepts a performance whose landing
  conflicted
- **THEN** `troupe status <run>` shows the landing accepted by `bob@example.com (no person)`

#### Scenario: A question's answer in the logs
- **WHEN** `sam` lists `sam@example.com`, and a person with that identity answers a flow's question
- **THEN** `troupe logs <run>` shows the answer by `sam@example.com (person sam)`

#### Scenario: No people configured
- **WHEN** config declares no people, and ada accepts a performance whose landing conflicted
- **THEN** `troupe status <run>` shows the landing accepted by `ada@example.com`, with nothing after it

#### Scenario: troupe acting by itself
- **WHEN** troupe lands a run's changes cleanly on the host `build-01`
- **THEN** status shows the landing by `core@build-01`, `clean`, with nothing after it

## MODIFIED Requirements

### Requirement: Status names the holders of each waiting item's role
`troupe status` without a run SHALL follow the role of each open question and open cue with its holders, as the
people spec defines them: `(held by sam)`, or `(held by you, sam)` when the reader holds it, `you` first and
then the other holders in handle order. When nobody holds the role it SHALL say `(nobody holds <role>)`. With no
people configured, an item for `director` SHALL be shown as before, with nothing after its role, and an item for any
other role SHALL say nobody holds it.

#### Scenario: Another person's question
- **WHEN** ada holds `director`, a flow asks `director` "Keep the v1 flag?", and sam runs `troupe status`
- **THEN** it lists `01JD9  review  step confirm asks director (held by ada): "Keep the v1 flag?"`

#### Scenario: A question you hold with someone else
- **WHEN** ada and sam hold `qa`, a flow asks `qa` "Ship 2.1?", and sam runs `troupe status`
- **THEN** its line reads `asks qa (held by you, ada): "Ship 2.1?"`

#### Scenario: A role nobody holds
- **WHEN** people are configured, nobody holds `qa`, and a flow asks `qa`
- **THEN** its line reads `asks qa (nobody holds qa): ...`

#### Scenario: An open cue's holders
- **WHEN** sam holds `director`, and the flow `review`'s landing conflicts in `NOTES.md`
- **THEN** its line reads `review  waiting for director (held by sam): the landing conflicts in NOTES.md`

#### Scenario: No people configured
- **WHEN** config declares no people, a flow asks `director`, and another asks `qa`
- **THEN** the first line reads `asks director: ...` as before, and the second `asks qa (nobody holds qa): ...`

## REMOVED Requirements

### Requirement: Status and logs name the person beside a human actor
**Reason**: Restated without gates (#898) as "Status and logs follow a human actor with its person".
**Migration**: None needed.

### Requirement: Perform names the holders of the role it stops for
**Reason**: Restated without gates (#898) as "Perform names the holders of the role it waits for".
**Migration**: None needed.
