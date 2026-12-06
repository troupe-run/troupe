## MODIFIED Requirements

### Requirement: A step names an actor or a tool
A flow's step SHALL name exactly one of `actor` or `tool`. A tool step's inputs SHALL be in `with`, a map from input
name to its value as written, or to a reference (spec: step-references). A tool step SHALL NOT have `direction` or
`approvers`. A step breaking any of these SHALL be refused, naming the flow, the step and the rule.

#### Scenario: A flow with a tool step
- **WHEN** a person sets the flow `review` with steps writer, `{tool: wait, with: {for: 10m}}`, reviewer
- **THEN** config holds the flow with three steps, the second a tool step

#### Scenario: Both actor and tool
- **WHEN** a person sets a flow whose step has both `actor: writer` and `tool: wait`
- **THEN** it is refused, naming the step and that a step names exactly one of actor or tool

#### Scenario: Approvers on a tool step
- **WHEN** a person sets a flow whose tool step has `approvers: [director]`
- **THEN** it is refused, naming the step and that a tool step reaches no gate

#### Scenario: A tool step whose input is a reference
- **WHEN** a person sets a flow declaring `delay`, a duration, with the step `{tool: wait, with: {for: {input: delay}}}`
- **THEN** config holds the flow, the step's `for` a reference to the input `delay`
