## MODIFIED Requirements

### Requirement: The landing lists every exit on its path
The event that lands a performance's work SHALL list, before troupe's landing entry, one entry for each step's run on
its path, in the order they ran, naming the step, its visit (from 1), the exit it took, who took it (the agent, the
person who answered, or troupe) and when, and the role and `holder` when the step was taken as a role.

#### Scenario: The landing of a flow with named exits
- **WHEN** the flow `post` runs `write` (exit `done`), then `review` (its agent chooses `approve`, routed to `land`),
  and the work applies cleanly
- **THEN** the acceptance's approvals are `write` visit 1 `done` by writer's agent, `review` visit 1 `approve` by
  editor's agent, then troupe's landing entry in role `troupe`, `clean`

### Requirement: The actor is never null
Lineage SHALL name an actor whose kind is `human`, `agent`, `system` or `unknown`. A `human` or `agent` actor SHALL
have an ID and the identity source that resolved it. A `system` actor, troupe acting by itself, SHALL have an ID
naming troupe's component and the host it runs on, and no source. `unknown` SHALL be explicit, for cases where nobody
can be known (such as a hand edit to a file), and SHALL NOT be used when identity resolution fails.

#### Scenario: A human actor
- **WHEN** a command run by a person records an event
- **THEN** the actor has kind `human`, an ID, and the source that resolved it

#### Scenario: An explicit unknown
- **WHEN** an event is recorded for a change whose author can't be known, such as a hand edit
- **THEN** the actor has kind `unknown`

#### Scenario: Null is never accepted
- **WHEN** lineage has a null or missing actor
- **THEN** recording fails

#### Scenario: troupe acting by itself
- **WHEN** troupe lands a flow's work cleanly at its landing check, on the host `build-01`
- **THEN** the acceptance's actor has kind `system` and the ID `core@build-01`, and no source

#### Scenario: A system actor with a source
- **WHEN** an event is recorded whose `system` actor has a source
- **THEN** recording fails with `events.lineage-invalid`, naming the actor, and nothing is written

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
- **WHEN** `ada` lists `ada@example.com`, and a person with that git `user.email` answers the audition's `approve`
  step `keep`
- **THEN** the answer's lineage actor, and the exit's entry in the landing's approvals, both name the person `ada`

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
- **WHEN** `ada` lists `ada@example.com` and accepts a performance's conflicted landing, and then `ada@example.com` is
  moved from `ada` to `sam`
- **THEN** the acceptance's lineage still names the person `ada`, and `troupe status <run>` shows `ada`

#### Scenario: A person added after an event
- **WHEN** an unmatched `bob@example.com` performs an actor, and `bob` is then added with that email
- **THEN** the performance's events still name person `none`

#### Scenario: Adding yourself
- **WHEN** config declares no people, and a person whose git `user.email` is `ada@example.com` runs
  `troupe config set 'people.ada.emails=["ada@example.com"]'`
- **THEN** that change's lineage actor has no `person`, and the next command they run names the person `ada`

### Requirement: An approval says whether its actor held the role
An exit's entry in `approvals` that names a role without `holder`, a `holder` without a role, or a `holder` that
isn't a boolean, SHALL be refused with
`events.lineage-invalid`, naming the approval, and nothing SHALL be written. troupe's landing entry SHALL have no
`holder`, and one with a `holder` SHALL be refused the same way.

#### Scenario: An approval without holder
- **WHEN** an event is recorded whose lineage's exit entry names a role but has no `holder`, or one that isn't a
  boolean
- **THEN** recording fails with `events.lineage-invalid`, naming the approval, and nothing is written

#### Scenario: troupe's entry with a holder
- **WHEN** an event is recorded whose lineage's troupe landing entry has a `holder`
- **THEN** recording fails with `events.lineage-invalid`, naming the approval, and nothing is written

## ADDED Requirements

### Requirement: Approvals come only from exits and the landing check
An event's `approvals` SHALL be empty unless the event lands a flow's work: the landing run's acceptance (spec:
landing-check). Its approvals SHALL list every exit chosen on the performance's path, in order, each naming who chose
it, and then troupe's landing outcome as troupe's own entry. An exit's entry SHALL name its actor and an RFC 3339 time in UTC,
and, when a person answered the step as a role, that role and `holder`.

#### Scenario: A config change
- **WHEN** a person runs `troupe config set`
- **THEN** the change's lineage has `approvals` empty

#### Scenario: An accept of held work
- **WHEN** a person accepts a failed flow's held work
- **THEN** the acceptance's lineage has `approvals` empty

#### Scenario: A clean landing
- **WHEN** ada answers the audition's `approve` step `keep`, and the landing is clean
- **THEN** the acceptance's lineage has two approvals: the exit `keep` chosen by ada, role `director`, `holder` true,
  then troupe's entry with its system actor, role `troupe` and outcome `clean`

#### Scenario: Between steps
- **WHEN** `lead` exits `done` and `reviewer` starts on its work
- **THEN** no event on `lead`'s run has approvals

### Requirement: Lineage names the performance of every event in it
Lineage SHALL record `performance`, the id of the performance an event belongs to, on every event in a performance's
stream or in a run's stream, whatever records it. Every other event SHALL have no `performance`. An event that breaks
either rule SHALL be refused with `events.lineage-invalid`, naming the field, and nothing SHALL be written.

#### Scenario: A run's events
- **WHEN** a person performs `tester`
- **THEN** every event in the performance's stream and in the run's stream names the performance in its lineage

#### Scenario: Settling a landing conflict
- **WHEN** a person accepts a performance whose landing conflicted
- **THEN** the acceptance and the performance's end both name the run's performance in their lineage

#### Scenario: A config change
- **WHEN** a person runs `troupe config set`
- **THEN** the change's lineage has no `performance` field

#### Scenario: A run event without a performance is refused
- **WHEN** an event in a run's stream is recorded with lineage that has no `performance`
- **THEN** recording fails with `events.lineage-invalid`, naming `performance`, and nothing is written

#### Scenario: A config event with a performance is refused
- **WHEN** a config change is recorded with lineage that names a performance
- **THEN** recording fails with `events.lineage-invalid`, naming `performance`, and nothing is written

#### Scenario: A malformed performance is refused
- **WHEN** an event is recorded with lineage whose `performance` is `null`, or isn't a UUID in canonical lowercase
  form
- **THEN** recording fails with `events.lineage-invalid`, and nothing is written

## REMOVED Requirements

### Requirement: Approvals come only from a gate
**Reason**: Gates are removed (#898): approvals come only from the exits chosen on a performance's path and troupe's
landing outcome, all on the event that lands the work.
**Migration**: See "Approvals come only from exits and the landing check".

### Requirement: Lineage names an event's performance
**Reason**: Its scenario answered a gate, which no longer exists (#898); the rule is unchanged.
**Migration**: See "Lineage names the performance of every event in it", which keeps the rule with a landing
conflict's settling as its example.
