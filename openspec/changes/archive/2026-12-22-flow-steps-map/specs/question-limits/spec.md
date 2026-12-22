# Spec Delta

## ADDED Requirements

### Requirement: A question's deadline that fails its step exits timeout
When `troupe resume` fails a step because its question's deadline passed (an `ask` step's, or an agent's mid-step
question's, whose limit fails, or whose recommendation no longer fits), the step's run SHALL record exit `timeout`, in
the batch of its `failed` end. When resume takes the recommendation instead, the ask step's run SHALL record exit
`done` once it ends.

#### Scenario: An ask that times out
- **WHEN** the ask step `confirm` has `onTimeout: fail`, its deadline has passed unanswered, and a person runs `troupe
  resume <performance>`
- **THEN** `confirm`'s run ends `failed`, records exit `timeout`, and the performance ends `failed`

#### Scenario: Troupe takes the recommendation
- **WHEN** the ask step `confirm` has `onTimeout: recommendation`, its deadline has passed, and a person resumes
- **THEN** troupe's answer is recorded, `confirm`'s run ends `succeeded` and records exit `done`, and the next step
  runs
