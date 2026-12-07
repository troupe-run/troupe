# Spec Delta

## MODIFIED Requirements

### Requirement: The transcript-kinds capability
The host SHALL offer the capability `transcript-kinds` at `initialize`. Capability names SHALL be a closed list in the
contract's schema: `transcript-kinds` and `step-tools`. A runner MAY accept `transcript-kinds`; a runner that has
nothing to label, such as one that passes on an engine's native output, SHALL NOT.

#### Scenario: troupe's offer
- **WHEN** troupe sends `initialize`
- **THEN** its capabilities are `transcript-kinds` and `step-tools`

#### Scenario: An unknown capability name
- **WHEN** an `initialize` answer names the capability `widgets`
- **THEN** it does not validate against the contract's schema

## ADDED Requirements

### Requirement: The step-tools capability
The host SHALL offer the capability `step-tools` at `initialize`. A runner that accepts it SHALL offer its agent the
step tools (spec: step-tools): `Steps` on every run, and `Output` when run start carries outputs. A runner that can't
SHALL NOT accept it.

#### Scenario: A runner that offers the tools
- **WHEN** troupe offers `step-tools` to the Ollama runner
- **THEN** its answer's capabilities include `step-tools`

#### Scenario: A runner that can't
- **WHEN** a runner whose engine can't be given troupe's tools is offered `step-tools`
- **THEN** its answer's capabilities don't include `step-tools`

### Requirement: Run start carries the actor's declared outputs
Run start MAY carry `outputs`: the actor's declared outputs, by name, each a value type declaration with `required`
and an optional `description`, and with them `zone`, the recording machine's zone, which `Output` reads values in.
troupe SHALL send both exactly when the actor declares outputs and the runner accepted `step-tools`.

#### Scenario: An actor with outputs
- **WHEN** writer declares `pr`, a number, and its run starts on a runner that accepted `step-tools`
- **THEN** run start's `outputs` holds `pr` with type `number` and `required` true, and its `zone` names the
  machine's zone

#### Scenario: An actor with none
- **WHEN** an actor that declares no outputs starts a run
- **THEN** run start has no `outputs` and no `zone`

### Requirement: A result carries the outputs set
A result event MAY carry `outputs`: each output the agent set, by name, as a recorded typed value. A runner SHALL
send none when run start carried no `outputs`, and troupe SHALL treat outputs sent then as a protocol violation.

#### Scenario: A result with an output
- **WHEN** an agent set `pr` to 12 and its runner sends its ok result
- **THEN** the result's `outputs` holds `pr` as `{"type": "number", "value": 12}`

#### Scenario: Outputs nobody asked for
- **WHEN** run start carried no `outputs` and the runner's result carries some
- **THEN** troupe treats it as a protocol violation

### Requirement: The step tools' definitions are published
The contract SHALL publish the `Steps` and `Output` tools' names, descriptions and closed input schemas in the
protocol directory, so a runner outside this repository offers the same tools as troupe's own.

#### Scenario: The SDK's definitions match
- **WHEN** the SDK's `Steps` and `Output` definitions are compared with the published schema
- **THEN** their input schemas are the published ones
