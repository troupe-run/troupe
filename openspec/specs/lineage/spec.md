# lineage Specification

## Purpose

Capability: `cap:lineage`

Makes every event troupe records explain itself: who made it, through what, when, why, as part of which change,
with whose approval, and in what version-control state, so history can always be traced and trusted.

## Requirements

### Requirement: Every recorded event carries lineage
Every event troupe records SHALL carry lineage that validates against the protocol's lineage schema. An event
without valid lineage SHALL be refused before anything is written.

#### Scenario: Lineage is present
- **WHEN** troupe records an event
- **THEN** the recorded line's lineage validates against the lineage schema

#### Scenario: Missing lineage is refused
- **WHEN** a caller tries to record an event without lineage, or with lineage that fails the schema
- **THEN** recording fails with an error naming the invalid field
- **AND** nothing is written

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

### Requirement: Lineage says how, when and why
Lineage SHALL record `via` (the surface the event came through, such as `cli`, `file` or `runner`), the time in UTC,
the reason (left out when none was given, never recorded as null), the change ID (the correlation ID shared by every
event that follows from one command, the sweep before a command counting as a command of its own), the cause, and the
approvals given (an empty list when none).

#### Scenario: Events from one command share a change ID
- **WHEN** one command records several events
- **THEN** every one has the same change ID
- **AND** a different command's events have a different change ID

#### Scenario: Time is UTC
- **WHEN** an event is recorded
- **THEN** its lineage time is an RFC 3339 timestamp in UTC

#### Scenario: No reason given
- **WHEN** a command records an event without a reason
- **THEN** its lineage has no `reason` field

#### Scenario: A null reason is refused
- **WHEN** an event is recorded with lineage whose `reason` is `null`
- **THEN** recording fails with `events.lineage-invalid`, and nothing is written

#### Scenario: A sweep's changes have a change ID of their own
- **WHEN** a command's sweep records a hand edit, and the command then records its own change
- **THEN** the hand edit's change ID differs from the command's
- **AND** every change that one sweep records shares one change ID

### Requirement: Lineage names each event's cause
Lineage SHALL name the event's cause, never null. An event a command records directly SHALL have a command cause
whose ID is its change ID. An event recorded in reaction to another SHALL have an event cause naming that event's
ID, and SHALL carry that event's change ID, so correlation follows a chain of reactions back to the command.

#### Scenario: A command's events
- **WHEN** a command records events directly
- **THEN** each has a command cause whose ID equals its change ID

#### Scenario: Reactions to an event
- **WHEN** a command records E1, and reacting to E1, E2, E3 and E4 are recorded
- **THEN** all four have E1's change ID
- **AND** E2, E3 and E4 each have an event cause naming E1's ID

#### Scenario: A reaction to a reaction
- **WHEN** E5 is recorded in reaction to E2, which was a reaction to E1
- **THEN** E5 has E1's change ID and an event cause naming E2

#### Scenario: A cause that names no event
- **WHEN** an event is recorded with an event cause naming an ID that isn't present
- **THEN** recording fails with an error naming the unknown cause
- **AND** nothing is written

#### Scenario: A command cause that disagrees with the change ID
- **WHEN** an event is recorded with a command cause whose ID differs from its change ID
- **THEN** recording fails, and nothing is written

### Requirement: Lineage records the version-control state
Lineage SHALL record the VCS adapter in use, the branch (left out when HEAD is detached or the adapter has no
branches; the adapter tells which) and HEAD (left out when there is no commit). An event made from a file SHALL also
record the file's theatre-relative path and the content hashes of the file before and after the change (each left
out for a file that didn't exist, or no longer exists). An event not made from a file SHALL have no `source`. None
of these SHALL be recorded as null.

#### Scenario: An event recorded on a git branch
- **WHEN** an event is recorded in a git theatre on branch `main`
- **THEN** its lineage names the git adapter, branch `main` and the current HEAD commit

#### Scenario: An event made from a file edit
- **WHEN** an event records a change to a file
- **THEN** its lineage holds the file's path relative to the theatre, with `/` separators, and the before and
  after content hashes

#### Scenario: An event made from a new file
- **WHEN** an event records a file that didn't exist before
- **THEN** its lineage's `source` has the path and `after`, and no `before`

#### Scenario: A theatre with no version control
- **WHEN** an event is recorded in a theatre using the plain filesystem adapter
- **THEN** its lineage names that adapter, with no `branch` and no `head`

#### Scenario: A detached HEAD
- **WHEN** an event is recorded in a git theatre whose HEAD is detached
- **THEN** its lineage names the git adapter and HEAD, with no `branch`

#### Scenario: A null in the version-control state is refused
- **WHEN** an event is recorded with lineage whose `vcs.branch`, `vcs.head`, `vcs.source`, `vcs.source.before` or
  `vcs.source.after` is `null`
- **THEN** recording fails with `events.lineage-invalid`, and nothing is written

### Requirement: Lineage is defined once, language-neutrally
The lineage shape SHALL be defined as JSON Schema in the protocol, and troupe's own types SHALL be checked against
it, so the two can't drift.

#### Scenario: Types and schema agree
- **WHEN** lineage built by troupe for each actor kind and each via is serialised
- **THEN** it validates against the lineage schema

### Requirement: Lineage records the stage an event's run was on
Lineage SHALL record `stage` for an event recorded on a stage: the stage's name and whether the actor's effects were
`enforced` or `unenforced`. An event recorded outside a stage SHALL have no `stage`. An unenforced stage SHALL name
the policy setting, and its source, that allowed it, in `allowedBy`; an enforced one SHALL have no `allowedBy`.

#### Scenario: An event recorded outside a stage
- **WHEN** a command records an event that isn't part of a run
- **THEN** its lineage has no `stage` field

#### Scenario: A run on the local stage
- **WHEN** a run on the local stage, allowed by `allow_unenforced_local_stage` from `env`, records an event
- **THEN** its lineage's `stage` names `local`, effects `unenforced`, and the setting and source that allowed it

#### Scenario: An enforced stage
- **WHEN** a run on a stage that enforces its effects records an event
- **THEN** its lineage's `stage` names the stage and effects `enforced`, with no `allowedBy`

#### Scenario: Unenforced without an allowance is refused
- **WHEN** an event is recorded with a `stage` whose effects are `unenforced` and that names nothing that allowed it
- **THEN** recording fails with `events.lineage-invalid`, and nothing is written

#### Scenario: A null stage is refused
- **WHEN** an event is recorded with lineage whose `stage` or `stage.allowedBy` is `null`
- **THEN** recording fails with `events.lineage-invalid`, and nothing is written

### Requirement: The event schemas say which events name a performance
The protocol's schema for each run and performance event SHALL require `performance` in its lineage. The schema for
every other event troupe defines SHALL refuse it.

#### Scenario: A run event's schema
- **WHEN** a recorded run event's lineage has no `performance`
- **THEN** it fails its topic's schema

#### Scenario: A config event's schema
- **WHEN** a recorded config change's lineage names a performance
- **THEN** it fails its topic's schema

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

### Requirement: The landing lists every exit on its path
The event that lands a performance's work SHALL list, before troupe's landing entry, one entry for each step's run on
its path, in the order they ran, naming the step, its visit (from 1), the exit it took, who took it (the agent, the
person who answered, or troupe) and when, and the role and `holder` when the step was taken as a role.

#### Scenario: The landing of a flow with named exits
- **WHEN** the flow `post` runs `write` (exit `done`), then `review` (its agent chooses `approve`, routed to `land`),
  and the work applies cleanly
- **THEN** the acceptance's approvals are `write` visit 1 `done` by writer's agent, `review` visit 1 `approve` by
  editor's agent, then troupe's landing entry in role `troupe`, `clean`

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

### Requirement: A role's step's exit approval is in the role, by its holder
In the landing's approvals (spec: lineage, "The landing lists every exit on its path"), the entry of a step whose
performer was a role SHALL carry the role and `holder: true`, and name as its actor who took the exit: the agent that
held the role, or troupe for `failed` and `timeout`. The entry of an actor's step SHALL carry neither.

#### Scenario: The landing of a flow with an agent's role
- **WHEN** the flow `publish` runs `write` (performer `writer`, exit `done`), then `review` (performer `editor`, held
  by `claude-editor`, which chooses `approve`, routed to `land`)
- **THEN** the landing's approvals list `write` visit 1 `done` by writer's agent with no role, then `review` visit 1
  `approve` by the agent `claude-editor`, role `editor`, `holder: true`

### Requirement: The landing's approvals number each step's visits
Each exit in the approvals of the event that lands a performance's work SHALL name the visit its run was of its step,
counted from 1 in the order that step's runs started, so a step on the path more than once is listed once per visit.

#### Scenario: Amended once, then approved
- **WHEN** the flow `post` runs `write`, `review` (chooses `amend`), `write`, then `review` (chooses `approve`, routed
  to `land`), and the work lands
- **THEN** the landing's approvals list `write` visit 1 `done`, `review` visit 1 `amend`, `write` visit 2 `done` and
  `review` visit 2 `approve`, in that order, before troupe's landing outcome

### Requirement: A person step's exit names the person, the role and holder
The `Run.Exited` of a person step that a person finished SHALL carry that person's lineage, its payload the step's
role and `holder` (true when they hold it, false with `--override`), and the landing's approvals entry for it SHALL
name the same. When troupe took the step's `timeout` exit, `Run.Exited` SHALL carry troupe's lineage, the role and
`holder: true`.

#### Scenario: The landing after a person's approval
- **WHEN** `write` exits `done`, sam does `review` as `editor` with `--exit approve`, and the landing is clean
- **THEN** the acceptance's approvals are `write` visit 1 `done` by writer's agent, `review` visit 1 `approve` by sam,
  role `editor`, `holder` true, then troupe's landing entry `clean`

#### Scenario: Done with an override
- **WHEN** bob, who doesn't hold `editor`, does `review` with `--override`
- **THEN** `review`'s `Run.Exited` names bob, role `editor`, `holder` false

#### Scenario: The deadline passed
- **WHEN** `review`'s deadline passes and a person resumes
- **THEN** `review`'s `Run.Exited` is `timeout`, with troupe's lineage, role `editor` and `holder` true
