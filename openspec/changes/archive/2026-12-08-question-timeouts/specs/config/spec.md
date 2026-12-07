## ADDED Requirements

### Requirement: The theatre sets a question's default time limit
The theatre's settings SHALL include `questions.timeout`, a duration longer than zero that's the default limit for a
question, and `questions.onTimeout`, `recommendation` or `fail`, what resume does after a question's deadline (spec:
questions). A step's own setting overrides each. Unset, a question has no limit, and a limit fails the step.

#### Scenario: Setting the theatre's limit
- **WHEN** a person runs `troupe config set theatre.questions.timeout=2d`
- **THEN** config's `theatre.questions.timeout` is `2d`, recorded as one change like any other

#### Scenario: An onTimeout the theatre doesn't take
- **WHEN** a person runs `troupe config set theatre.questions.onTimeout=ignore`
- **THEN** it is refused, naming `theatre.questions.onTimeout`, `recommendation` and `fail`, and nothing is recorded
