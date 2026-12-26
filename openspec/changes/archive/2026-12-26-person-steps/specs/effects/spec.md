## ADDED Requirements

### Requirement: A person step's run has no audit
A person step's run SHALL record no effect check and no audit: a person declares no effects. Status and logs SHALL say
that a person did the step and that their changes weren't checked against declared effects, and SHALL NOT present it
as audited.

#### Scenario: Status of a person's step
- **WHEN** sam did the person step `review` with a commit changing `post.md`, and a person runs `troupe status <run>`
- **THEN** it shows the step done by sam, as `editor`, with its changes, and says a person's work isn't checked against
  declared effects, with no audit line
