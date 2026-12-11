## REMOVED Requirements

### Requirement: There are four tool names
**Reason**: Its scenario "A tool not built yet" no longer holds once `wait-for` is available.
**Migration**: Replaced by "There are four tool names, all available", which keeps the refusal of an unknown name.

## MODIFIED Requirements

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

#### Scenario: wait-for mid-step
- **WHEN** troupe reads `wait-for`'s declaration
- **THEN** its `midStep` has the required inputs `source`, `pr` and `transition`, and the optional input `repo`

#### Scenario: A tool that doesn't pause with midStep
- **WHEN** a declaration has `pauses` false and a `midStep`
- **THEN** the schema refuses it

## ADDED Requirements

### Requirement: There are four tool names, all available
A tool's name SHALL be one of `wait`, `wait-until`, `ask` and `wait-for`. Any other name SHALL be refused, naming
the four. All four SHALL be available.

#### Scenario: A tool that doesn't exist
- **WHEN** a person sets a flow whose step is `tool: run`
- **THEN** it is refused, saying there's no tool named `run` and that tools are wait, wait-until, ask and wait-for

#### Scenario: wait-for is available
- **WHEN** a person sets a flow whose step is `{tool: wait-for, with: {source: github, pr: 12, transition: merged}}`
- **THEN** config holds the flow

### Requirement: wait-for is declared in the contract's shape
`wait-for` SHALL be declared as data in the contract's shape. Its inputs SHALL be `source` (text: troupe checks it names a source
it knows), `pr` (a whole number from 1), `transition` (a choice of `opened`, `ready`, `blocked`, `merged` and
`closed`), each required, and `repo` (text), optional. Its outputs SHALL be `pr`, `repo`, `transition`, `at`, `by`
and `reasons`, of which `pr`, `repo`, `transition` and `at` are always present. It SHALL pause.

#### Scenario: wait-for's declaration
- **WHEN** troupe reads the declaration of `wait-for`
- **THEN** it has the required inputs `source`, `pr` and `transition`, the optional input `repo`, and it pauses

#### Scenario: A source troupe doesn't know is refused at set
- **WHEN** a person sets a flow whose wait-for step has `with.source: gitlab`
- **THEN** it is refused, naming the step, `with.source` and the sources troupe knows, github
