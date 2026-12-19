## ADDED Requirements

### Requirement: A role's rename carries the approvers that name it
When a role is renamed, the same change SHALL set `approvers` on every actor, and `steps` on every flow with a step
whose `approvers` name the old name, replacing the old name with the new one in place, each as an ordinary entry. A
list's order and every other name in it SHALL be kept.

#### Scenario: An actor's approvers
- **WHEN** `tester`'s approvers are `[troupe, qa]`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename and an entry setting `actors.tester.approvers` to `[troupe, quality]`

#### Scenario: A flow step's approvers
- **WHEN** the flow `review`'s second step sets `approvers: [qa]`, and a person runs
  `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename and an entry setting `flows.review.steps`, whose second step's approvers are
  `[quality]` and whose other steps are as they were

#### Scenario: An actor that names another role
- **WHEN** `writer`'s approvers are `[troupe, director]`, and a person renames `roles.qa`
- **THEN** the change sets nothing on `writer`

#### Scenario: A flow that asks and approves the same role
- **WHEN** the flow `release` has an `ask` step with `to: qa` and a step with `approvers: [qa]`, and a person runs
  `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename and one entry setting `flows.release.steps`, whose `ask` step has
  `to: quality` and whose other step's approvers are `[quality]`

