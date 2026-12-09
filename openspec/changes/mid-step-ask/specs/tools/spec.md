## REMOVED Requirements

### Requirement: A declaration says whether a tool can be called mid-step
**Reason**: Its scenario "ask isn't callable mid-step yet" no longer holds once `ask` has `midStep`.
**Migration**: Replaced by "A declaration's midStep says whether a tool can be called mid-step", which says the same
with `ask`'s mid-step form among its scenarios.

## ADDED Requirements

### Requirement: A declaration's midStep says whether a tool can be called mid-step
A tool's declaration MAY have `midStep`, holding the inputs an agent gives when it calls the tool mid-step, in the
same shape as `inputs`. A tool SHALL be callable mid-step exactly when its declaration has `midStep`, and its call's
result SHALL be its outputs. Only a tool that pauses SHALL have `midStep`.

#### Scenario: wait mid-step
- **WHEN** troupe reads `wait`'s declaration
- **THEN** its `midStep` has one required input, `for`, a duration

#### Scenario: wait-until mid-step
- **WHEN** troupe reads `wait-until`'s declaration
- **THEN** its `midStep` has one required input, `until`, a datetime with an offset required, and no `zone`

#### Scenario: ask mid-step
- **WHEN** troupe reads `ask`'s declaration
- **THEN** it has a `midStep`

#### Scenario: A tool that doesn't pause with midStep
- **WHEN** a declaration has `pauses` false and a `midStep`
- **THEN** the schema refuses it

### Requirement: ask's mid-step inputs are its question, with a recommendation required
`ask`'s `midStep` inputs SHALL be `headline`, `synopsis`, `detail`, `answer`, `recommendation` and `to`, each shaped
as its step input is, of which `headline`, `answer` and `recommendation` are required. They SHALL NOT include a time
limit. Its call's result SHALL be its outputs: `answer`, `reason`, `by` and `role`.

#### Scenario: ask's mid-step declaration
- **WHEN** troupe reads `ask`'s `midStep`
- **THEN** it has the required inputs `headline`, `answer` and `recommendation`, the optional `synopsis`, `detail` and
  `to`, and no `timeout` or `onTimeout`
