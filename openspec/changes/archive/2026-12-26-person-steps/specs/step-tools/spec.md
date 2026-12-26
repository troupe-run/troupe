## MODIFIED Requirements

### Requirement: Steps lists every earlier step
`Steps()` SHALL list each earlier step of the performance, in the order they ran: its id and `#<seq>`, its kind
(`actor`, `tool` or `person`), its performer, tool or role, who did a person's step, its outcome, its exit, and each
input and output with its name, type and value as recorded. In a performance's first step it SHALL say there are no
earlier steps.

#### Scenario: A writer before a tester
- **WHEN** the step `write`, performed by writer, set `pr` to 12 and exited `done`, and tester's step calls `Steps()`
- **THEN** the result lists step `write` (`#1`), kind `actor`, performer `writer`, outcome `succeeded`, exit `done`,
  and the output `pr`, a number, 12

#### Scenario: A person's step before an agent's
- **WHEN** sam, who holds `editor`, did the step `review` for it with the exit `amend`, and `write`'s second visit
  calls `Steps()`
- **THEN** the result lists step `review` (`#2`) with role `editor`, done by sam, its outcome and exit `amend`; and
  for a person's step nobody did by its deadline, it says nobody did it

#### Scenario: A one-step performance
- **WHEN** an actor performed on its own calls `Steps()`
- **THEN** the result says there are no earlier steps, and isn't an error
