# Spec Delta

## MODIFIED Requirements

### Requirement: Init's result names the actors and the flow it defined
An `init` result for an audition SHALL name each actor it defined, with its runner, in the flow's order, and the flow,
with its name, its `start` and its steps in the order they run, each with its id, its performer and the approvers its
gate tries. A result with no audition SHALL name neither.

#### Scenario: An audition's result
- **WHEN** an `init` request with an audition on the `scripted` runner succeeds, or is rehearsed
- **THEN** its result's `actors` are `lead` and `reviewer`, each with runner `scripted`, and its `flow` is `review`
  with `start: lead` and the steps `lead` (performer `lead`, approvers `troupe`, `director`), then `reviewer`
  (performer `reviewer`, approvers `director`)

#### Scenario: Plain init names none
- **WHEN** an `init` request with no audition succeeds
- **THEN** its result has no `actors` and no `flow`
