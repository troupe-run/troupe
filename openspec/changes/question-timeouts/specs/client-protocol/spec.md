## ADDED Requirements

### Requirement: Status's open question carries its limit
Each open question in the status result whose question has a limit SHALL carry its deadline, its `onTimeout` and
whether it's overdue as of the status request. One with no limit SHALL carry none of them.

#### Scenario: Status's overdue question
- **WHEN** a flow asks at step 1 with a limit whose deadline has passed, and a surface sends a status request
- **THEN** its entry in `questions` holds the deadline, `onTimeout` and `overdue: true`, and validates against the
  status result schema

#### Scenario: A question with no limit
- **WHEN** a flow asks at step 1 with no limit, and a surface sends a status request
- **THEN** its entry in `questions` holds no deadline, `onTimeout` or `overdue`
