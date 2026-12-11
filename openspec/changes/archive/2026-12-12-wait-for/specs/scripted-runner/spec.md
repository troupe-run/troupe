## ADDED Requirements

### Requirement: A script can expect the error it was carried on with
A pausing `tool` step MAY have `resumedError`: text the error result it's carried on with must hold, never beside
`resumed`. A result that isn't an error, or doesn't hold the text, SHALL end the run with an error result naming the
step; so SHALL an error result for a step with `resumed`.

#### Scenario: Expecting a wait-for's missing pull request
- **WHEN** a `tool` step calls `wait-for` for PR 99 with `resumedError` `no pull request #99`, and troupe carries the
  run on with that error
- **THEN** the step passes, and the script goes on

#### Scenario: Outputs where an error was expected
- **WHEN** a `tool` step has `resumedError`, and the run is carried on with outputs
- **THEN** the run ends with an error result naming the step

#### Scenario: Both kinds of expectation
- **WHEN** a `tool` step has both `resumed` and `resumedError`
- **THEN** the script is refused before anything plays, naming the step
