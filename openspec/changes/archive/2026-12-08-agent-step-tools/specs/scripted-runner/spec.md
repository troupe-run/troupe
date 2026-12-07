# Spec Delta

## ADDED Requirements

### Requirement: The scripted runner supplies outputs from its script
The scripted runner SHALL take the `step-tools` capability. Its `tool` steps SHALL be able to call `Steps`, and
`Output` when run start carries outputs, through the SDK's tools. A result event in its script SHALL be sent with the
`outputs` the script gives it, as written.

#### Scenario: A script that sets an output
- **WHEN** writer declares `pr`, a number, and its script calls `Output` with `pr` and 12 in a `tool` step, then sends
  an ok `result` whose `outputs` hold `pr` as 12
- **THEN** the run succeeds, and its end records `pr` as 12

#### Scenario: A script that reads earlier steps
- **WHEN** step 2's script has a `tool` step calling `Steps` after step 1 set `pr` to 12
- **THEN** its `tool_result` lists step 1 with `pr` as 12
