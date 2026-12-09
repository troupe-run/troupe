## MODIFIED Requirements

### Requirement: Run start carries the actor's declared outputs
Run start MAY carry `outputs`: the actor's declared outputs, by name, each a value type declaration with `required`
and an optional `description`, and with them `zone`, the recording machine's zone, which `Output` reads values in.
troupe SHALL send `outputs` exactly when the actor declares outputs and the runner accepted `step-tools`, and `zone`
when it sends `outputs` or offers `ask`, whose recommendation is read in it.

#### Scenario: An actor with outputs
- **WHEN** writer declares `pr`, a number, and its run starts on a runner that accepted `step-tools`
- **THEN** run start's `outputs` holds `pr` with type `number` and `required` true, and its `zone` names the
  machine's zone

#### Scenario: An actor with none
- **WHEN** an actor that declares no outputs, and isn't offered `ask`, starts a run
- **THEN** run start has no `outputs` and no `zone`

#### Scenario: An actor offered ask with no outputs
- **WHEN** an actor that lists `ask` and declares no outputs starts a run on a runner that accepted `resume`
- **THEN** run start has no `outputs`, and its `zone` names the machine's zone

## ADDED Requirements

### Requirement: A pausing tool's shaped input carries its schema
A pausing tool's mid-step input in run start SHALL be typed, with its `value` declaration, or shaped, with the `$id`
of its shape and that shape's JSON Schema in full, with no reference left to resolve. A paused result's `input` SHALL
hold a shaped input as the JSON the model gave.

#### Scenario: ask in run start
- **WHEN** troupe starts a run of an actor that lists `ask`, on a runner that accepted `resume`
- **THEN** run start's `pausing` holds `ask` with `headline`, `answer` and `recommendation` required, each shaped,
  with its schema

#### Scenario: Pausing on ask
- **WHEN** a model's valid `ask` call is call `c3`
- **THEN** the runner's paused result names `c3`, `ask`, and the question's fields as the model gave them

### Requirement: The host re-checks an ask it's paused on
The host SHALL check a paused result naming `ask` as the SDK checks the call. One whose question isn't valid SHALL be
a protocol violation, since a runner pauses only on a call it found valid.

#### Scenario: A runner that paused on a headline alone
- **WHEN** a runner sends a paused result naming `ask` whose input has a headline, an answer and a recommendation,
  and no synopsis or detail
- **THEN** the host treats it as a protocol violation
