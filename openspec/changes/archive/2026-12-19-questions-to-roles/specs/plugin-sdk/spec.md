## MODIFIED Requirements

### Requirement: The SDK checks a question as troupe does
The SDK SHALL check a question as asked, with the standard library only, by the rules troupe's question schema
publishes and the rules across its fields, and SHALL check its `to` against the roles its caller gives: for an agent's
call, the roles run start's `ask` offers. troupe SHALL check a flow's `ask` step with the same code, given the roles
config declares, so an agent's question and a flow's are refused for the same problems, worded the same way.

#### Scenario: A headline alone, both ways
- **WHEN** the same question, with a headline and an answer type and no synopsis or detail, is checked as a flow's
  `ask` step and as an agent's call
- **THEN** both are refused for the same problem, the step's naming `with.synopsis` and the call's `synopsis`

#### Scenario: A role that isn't offered, both ways
- **WHEN** config declares `director` and `qa`, and the same question with `to: reviewer` is checked as a flow's `ask`
  step and as an agent's call
- **THEN** both are refused for the same problem, naming the field and the roles `director` and `qa`

#### Scenario: A role that's offered
- **WHEN** run start's `ask` offers `director` and `qa`, and a model's valid `ask` call has `to: qa`
- **THEN** the SDK's tools return a pause on the call
