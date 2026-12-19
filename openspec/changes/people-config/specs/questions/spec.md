## RENAMED Requirements

- FROM: `### Requirement: Only a person holds director until roles config`
- TO: `### Requirement: For now, any person can answer a question for director`

## MODIFIED Requirements

### Requirement: For now, any person can answer a question for director
Until troupe checks who answers for a role, any person whose identity resolves in the theatre SHALL be able to answer
a question for `director`, whether or not config says they hold it. An answer from an identity whose kind is `agent`
SHALL be refused with `question.not-a-holder`, naming the role and saying that, for now, only a person can answer for
a role.

#### Scenario: An agent answering
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe answer <performance> yes --reason "fine"` is run
- **THEN** it is refused with `question.not-a-holder`, saying only a person can answer for a role for now, and the
  question stays open
