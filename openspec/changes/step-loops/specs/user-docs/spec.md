## ADDED Requirements

### Requirement: A stagecraft page loops a flow until it's approved
The user docs SHALL have a stagecraft page that performs, on the scripted runner, a flow whose review step sends the
work back to its writer until it approves, showing each visit, the landing's approvals and the visit limit. The flows
concept page and the glossary's *visit* SHALL link it.

#### Scenario: What the page shows
- **WHEN** a reader follows the page
- **THEN** it shows a flow with `amend: write`, `troupe: step write (visit 2)` on standard error, `troupe status`
  naming `review (visit 2)` and each visit's exit, the landing's approvals in the event files listing `review` visit 1
  `amend` and visit 2 `approve`, and a rehearsal showing each step's visit limit and its source

#### Scenario: The limit
- **WHEN** a reader reaches the page's section on the visit limit
- **THEN** it shows a step with `visits: 2` whose third visit doesn't run, the routing step's exit `failed` with
  reason `visit-limit`, and how to settle the held work
