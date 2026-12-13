## MODIFIED Requirements

### Requirement: Rehearsing a flow shows its tool steps
A rehearsal of a flow SHALL show each tool step with its tool, its step id when it has one, and its inputs as typed
values (an ask's answer as its type), beside its actor steps, with what the step would resolve as it starts: an
input reference's value, an earlier step's output reference as what it names, an ask's role and time limit, and a
wait-for's source, endpoint, repository and time limit. It SHALL record nothing.

#### Scenario: Rehearsing a flow with a wait
- **WHEN** a person rehearses the flow writer, wait 10m, reviewer
- **THEN** it shows step 2 as `wait` with `for` 10m, and nothing is recorded

#### Scenario: Rehearsing a flow with every cue
- **WHEN** a person rehearses a flow of an actor step with id `build`, a `wait` with id `pause` whose `for` is the
  flow's input `delay`, a `wait-until`, an `ask`, a `wait-for` and a `wait` whose `for` is
  `{step: pause, output: for}`, giving `--input delay=5m`
- **THEN** it shows six steps: the actor's as before, the first wait's id and `for` 5m, the wait-until's `until` and
  zone, the ask's headline, its answer's type, its role and its time limit, the wait-for's source, endpoint,
  repository and time limit, and the last wait's `for` as `from step pause's for`

## ADDED Requirements

### Requirement: A rehearsal records, asks and calls nothing
A rehearsal of a perform SHALL record no event, open no question, and ask no source or credential tool, whatever
cues its steps use.

#### Scenario: Rehearsing every cue changes nothing
- **WHEN** a person rehearses a flow that uses `wait`, `wait-until`, `ask` and `wait-for`
- **THEN** the theatre's events are unchanged, `troupe status` lists no open question, and the source sees no request

### Requirement: A rehearsal refuses what perform refuses, with the same code
A refusal a rehearsal catches before any step would start (a bad reference, a malformed tool input, an unknown
source, a missing input or one its type or bounds refuse) SHALL carry the code `troupe perform` refuses it with.

#### Scenario: The same refusal from perform and its rehearsal
- **WHEN** a flow's tool step names an output its earlier step doesn't declare, or has an input its tool refuses, or
  a wait-for names a source troupe doesn't know, and a person runs `troupe perform` and `troupe perform --rehearse`
- **THEN** both are refused with the same code, and nothing is recorded

### Requirement: An actor's rehearsal shows only its run
A rehearsal of an actor, or of a flow of actor steps only, SHALL show only what an actor's run would start with:
none of a tool step's fields.

#### Scenario: An actor-only flow
- **WHEN** a person rehearses a flow of two actor steps
- **THEN** each step shows its actor, runner, stage, effects, effect check, config, character, direction,
  workspace, runtime, passthrough and approvers, and no step id, role, time limit or source
