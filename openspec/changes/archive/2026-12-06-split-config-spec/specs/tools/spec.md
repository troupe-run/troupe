## MODIFIED Requirements

### Requirement: A tool step's inputs are checked when the flow is set or swept
When a flow is set, or a hand edit is swept, each tool step's `with` SHALL be checked against its tool's
declaration: an input it doesn't declare, a required input that's missing, and a value its type refuses SHALL each
be refused, naming the flow, the step, the field and what's valid, never repeating the value (spec: config-commands,
"A refused config value is repeated nowhere"). Nothing SHALL be recorded.

#### Scenario: A duration in words
- **WHEN** a person sets a flow whose step is `{tool: wait, with: {for: soon}}`
- **THEN** it is refused, naming the step, `with.for` and the duration form, such as `10m` or `1h30m`, without `soon`

#### Scenario: A missing input
- **WHEN** a person sets a flow whose step is `{tool: wait}`
- **THEN** it is refused, naming the step and `with.for` as required

#### Scenario: An input wait doesn't take
- **WHEN** a person sets a flow whose step is `{tool: wait, with: {for: 10m, until: "09:00"}}`
- **THEN** it is refused, naming `with.until` and that `wait` takes `for`

#### Scenario: A hand edit swept
- **WHEN** a person edits a flow's file so a tool step's `for` is `10 minutes`, and runs a command that sweeps
- **THEN** the sweep refuses it as setting it would, and config keeps the flow as it was
