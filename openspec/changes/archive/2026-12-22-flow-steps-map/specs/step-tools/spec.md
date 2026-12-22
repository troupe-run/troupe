# Spec Delta

## MODIFIED Requirements

### Requirement: Steps lists every earlier step
`Steps()` SHALL list each earlier step of the performance, in the order they ran: its id and `#<seq>`, its kind
(`actor` or `tool`), its performer or tool, its outcome, its exit, and each input and output with its name, type and
value as recorded. In a performance's first step it SHALL say there are no earlier steps.

#### Scenario: A writer before a tester
- **WHEN** the step `write`, performed by writer, set `pr` to 12 and exited `done`, and tester's step calls `Steps()`
- **THEN** the result lists step `write` (`#1`), kind `actor`, performer `writer`, outcome `succeeded`, exit `done`,
  and the output `pr`, a number, 12

#### Scenario: A one-step performance
- **WHEN** an actor performed on its own calls `Steps()`
- **THEN** the result says there are no earlier steps, and isn't an error

### Requirement: Steps reads one step in full
`Steps(step: "<id>")` SHALL give the earlier step with that id, or the earlier step that ran `<seq>`th for `#<seq>`,
with its status, its exit, its changes' state for an actor step, and each input and output in full. Any other value
SHALL be an error result naming it and listing the earlier steps' ids and seqs.

#### Scenario: By id
- **WHEN** tester calls `Steps(step: "write")` after the step `write`
- **THEN** the result is step `write`, `#1`, with its outcome, its exit, its changes' state and its output `pr`

#### Scenario: A step that isn't earlier
- **WHEN** tester, the second step to run, calls `Steps(step: "#3")`
- **THEN** the result is an error naming `#3` and listing `write` (`#1`)

### Requirement: An actor's outputs reach later steps
An actor step's recorded outputs SHALL be in the next step's brief, in the step's `step.json`, and in its folder's
`output.json`, the same file a tool's step has.

#### Scenario: The next step's brief
- **WHEN** the step `write`, performed by writer, succeeded having set `pr` to 12, and the step `review` is next
- **THEN** reviewer's direction names writer's output `pr` as 12, and `.troupe/performance/1-write/output.json` holds
  it
