## ADDED Requirements

### Requirement: A script can pause on a pausing tool's call
The scripted runner SHALL accept `resume`. A `tool` step naming a tool in run start's `pausing`, with valid input,
SHALL pause the run: the runner writes its place in the script as its conversation and sends a `paused` result. When
the run is carried on, it SHALL send `init` and the call's `tool_result`, then play the steps after the `tool` step.

#### Scenario: A tester that waits
- **WHEN** a script is `init`, a `tool` step calling `wait` with `{"for": "15m"}`, a `writeFile` and an `ok` result,
  and `wait` is offered
- **THEN** the run pauses after the `tool_call`, and once carried on, the runner sends `init`, the `tool_result`,
  writes the file and sends `ok`

#### Scenario: A pausing tool that isn't offered
- **WHEN** a script's `tool` step calls `wait`, run start has no `pausing`, and the step expects an error
- **THEN** the call's result is an error naming `wait` as unknown, and the script plays on

### Requirement: A script can check the result it was carried on with
A pausing `tool` step MAY have `resumed`: output fields and the values the call's result must hold. A result that
doesn't hold them SHALL end the run with an error result naming the step and the field.

#### Scenario: Expecting a wait cut short
- **WHEN** a `tool` step calling `wait` has `resumed` `{"early": "yes"}`, and the run is resumed when it's due
- **THEN** the run ends with an error result naming the step and `early`
