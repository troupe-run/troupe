## MODIFIED Requirements

### Requirement: The tools are file tools, with no shell
The SDK SHALL offer seven file tools: `Read`, `Write`, `Edit`, `Glob`, `Grep`, `Delete` and `Move`, and beside them
the pausing tools run start's `pausing` names, if any. Each SHALL come with a definition a runner can give its model:
its name, a description and a closed JSON Schema for its input. There SHALL be no tool that runs a command.

#### Scenario: The definitions a runner offers
- **WHEN** a runner asks the SDK for its tool definitions for a run start with no `pausing`
- **THEN** it gets the seven tools, each with a name, a description and an input schema whose objects are closed

#### Scenario: The definitions with pausing tools
- **WHEN** a runner asks the SDK for its tool definitions for a run start whose `pausing` names `wait`
- **THEN** it gets the seven tools and `wait`, with the description and input schema run start gave

#### Scenario: A model asks for a shell
- **WHEN** a model calls a tool named `Bash`
- **THEN** the result is an error naming `Bash` as unknown and listing the tools offered, and nothing runs

## ADDED Requirements

### Requirement: A pausing tool's call is checked before it pauses
A call to a pausing tool SHALL be checked against the input schema run start gave it. A malformed call SHALL be an
error result naming the field and the form, and the run SHALL go on. Only a call that passes SHALL pause the run.

#### Scenario: A wait-until with a time of day
- **WHEN** a model calls `wait-until` with `{"until": "09:00"}`
- **THEN** the result is an error saying `until` is a full timestamp with an offset, such as
  `2026-12-08T09:00:00+11:00`, and the run goes on

#### Scenario: A wait for a duration that isn't one
- **WHEN** a model calls `wait` with `{"for": "10 minutes"}`
- **THEN** the result is an error naming `for` and the duration form (`90s`, `10m`, `1h30m`, `2d`), and the run goes
  on

#### Scenario: A valid wait
- **WHEN** a model calls `wait` with `{"for": "15m"}`
- **THEN** the call pauses the run, and no result is sent until it's carried on

### Requirement: A pausing call pauses after the rest of its turn
When a model's answer holds a valid pausing call among other calls, the SDK SHALL carry the other calls out first, in
order, then pause on the pausing call. A second pausing call in the same answer SHALL be an error result saying only
one pausing call is taken per turn.

#### Scenario: A read beside a wait
- **WHEN** a model's answer calls `wait` with `{"for": "15m"}` and then `Read` on `README.md`
- **THEN** `Read` is carried out and its result kept in the conversation, then the run pauses on `wait`

#### Scenario: Two waits in one answer
- **WHEN** a model's answer calls `wait` twice
- **THEN** the run pauses on the first, and the second's result is an error saying only one pausing call is taken per
  turn
