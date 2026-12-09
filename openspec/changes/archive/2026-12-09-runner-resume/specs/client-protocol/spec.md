## MODIFIED Requirements

### Requirement: The logs result holds the run's log
The `logs` result SHALL hold `log`, the run's entries in recorded order. Each entry SHALL say its `kind`: `event`
for a run event, with its `seq`; `run-notice` for a recorded notice; `run-paused` for an actor's run's pause
mid-step, with its cue and call; `run-resumed` for its resume, with who, whether early and why. Only `event` has a
`seq`. Every entry SHALL name the run and when it was recorded. Following's updates SHALL carry the same entries.

#### Scenario: A log with a notice
- **WHEN** a client reads the `logs` result of a run that recorded a `run.retrying` notice after its `retry` event
- **THEN** its `log` holds an entry of kind `event` for the `retry` event, then one of kind `run-notice` holding
  the notice
- **AND** the result validates against the `logs` result schema

#### Scenario: A recorded notice while following
- **WHEN** a client follows a run that records a notice
- **THEN** it receives an update of kind `run-notice`, distinct from the `notice` updates `logs` itself sends

#### Scenario: A logged notice with a seq
- **WHEN** a `logs` result's entry has kind `run-notice` and a `seq`
- **THEN** it doesn't validate against the `logs` result schema

#### Scenario: A log with a mid-step pause
- **WHEN** a client reads the `logs` result of tester's run, which called `wait` as call `c7`, was resumed early and
  finished
- **THEN** its `log` holds the `tool_call` event and the paused `result`, then an entry of kind `run-paused` naming
  `c7`, `wait` and the cue, then one of kind `run-resumed` naming who resumed it and that it was early, then the
  resumed part's events
- **AND** the result validates against the `logs` result schema
