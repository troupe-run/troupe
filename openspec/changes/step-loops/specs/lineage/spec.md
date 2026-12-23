## ADDED Requirements

### Requirement: The landing's approvals number each step's visits
Each exit in the approvals of the event that lands a performance's work SHALL name the visit its run was of its step,
counted from 1 in the order that step's runs started, so a step on the path more than once is listed once per visit.

#### Scenario: Amended once, then approved
- **WHEN** the flow `post` runs `write`, `review` (chooses `amend`), `write`, then `review` (chooses `approve`, routed
  to `land`), and the work lands
- **THEN** the landing's approvals list `write` visit 1 `done`, `review` visit 1 `amend`, `write` visit 2 `done` and
  `review` visit 2 `approve`, in that order, before troupe's landing outcome
