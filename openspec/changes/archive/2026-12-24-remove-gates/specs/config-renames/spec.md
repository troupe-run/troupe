## REMOVED Requirements

### Requirement: A role's rename carries the approvers that name it
**Reason**: Gates are removed (#898): no actor or step has approvers, so a role's rename has none to carry.
**Migration**: None needed. A role's rename still carries every `to` that names it: the theatre's and each actor's
`questions.to`, and each flow's `ask` steps' `with.to` ("A role's rename carries every to that names it").
