# Spec Delta

## MODIFIED Requirements

### Requirement: An approvers list names one role other than troupe
An approvers list SHALL name at most one role other than `troupe`, since a gate can't yet pass on from a role it has
cued. A list naming more SHALL be refused when config is set or swept, recording nothing, saying that only one role
after `troupe` can be reached until approvals can time out, and giving the list that keeps its first role other than
`troupe`. The refusal SHALL NOT name an issue.

#### Scenario: Two roles after troupe
- **WHEN** config declares `qa`, and a person sets `actors.tester.approvers` to `["troupe", "qa", "director"]`
- **THEN** it is refused with `config.invalid`, naming `actors.tester.approvers` and saying "only one role after
  troupe can be reached until approvals can time out: use [troupe, qa]"
- **AND** nothing is recorded

#### Scenario: Two roles and no troupe
- **WHEN** config declares `qa`, and a person sets `actors.tester.approvers` to `["qa", "director"]`
- **THEN** it is refused, saying only one role can be reached until approvals can time out, and to use `[qa]`

#### Scenario: A flow step's approvers
- **WHEN** config declares `qa`, and a flow's step sets `approvers: [troupe, qa, director]`
- **THEN** it is refused, naming the step and saying a step's gate tries its actor's approvers (spec: flows), not by
  this rule
