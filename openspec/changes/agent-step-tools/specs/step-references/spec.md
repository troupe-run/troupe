# Spec Delta

## MODIFIED Requirements

### Requirement: A reference must name something that will be there
When a flow is set or swept, each reference SHALL be refused, naming the flow, the step, the field and the rule,
when: an `{input}` names an input the flow doesn't declare; a `{step}` names no step's id; it names its own step or
a later one; or that step's tool or actor doesn't declare the output named.

#### Scenario: An input the flow doesn't declare
- **WHEN** a flow's tool step has `with: {for: {input: delay}}` and the flow declares no `delay`
- **THEN** it is refused, naming the step, `with.for` and that the flow has no input `delay`

#### Scenario: A later step
- **WHEN** step 2's `with` names `{step: later, output: due}` and `later` is step 3's id
- **THEN** it is refused, naming step 2 and that a reference names an earlier step

#### Scenario: An actor step
- **WHEN** step 2's `with` names `{step: write, output: url}`, `write` is an actor step's id, and its actor, writer,
  declares only `pr`
- **THEN** it is refused, naming writer's outputs: pr

#### Scenario: An output the tool doesn't declare
- **WHEN** step 2's `with` names `{step: pause, output: when}` and step 1, `pause`, is a `wait`
- **THEN** it is refused, naming `wait`'s outputs: for, due, resumed and early

## ADDED Requirements

### Requirement: A reference can take an actor step's output
A `{step, output}` reference SHALL take an output an earlier actor step's actor declares, checked for fit as a tool's
output is, and resolved from the outputs that step's run's end recorded. An optional output the step didn't set SHALL
end the referring step's run `could-not-start`, naming the reference.

#### Scenario: The PR writer opened
- **WHEN** writer declares `pr`, a number, step 1 `write` ran writer and set `pr` to 12, and step 2 is a tool step
  whose number input takes `{step: write, output: pr}`
- **THEN** step 2's run start records that input as 12

#### Scenario: The wrong type
- **WHEN** writer declares `pr`, a number, and a wait step has `with: {for: {step: write, output: pr}}`
- **THEN** it is refused, naming `with.for`, that `pr` is a number and that `for` takes a duration

#### Scenario: An optional output not set
- **WHEN** writer declares `summary`, optional, didn't set it, and a later tool step's input takes
  `{step: write, output: summary}`
- **THEN** that step's run ends `could-not-start`, naming the reference and that writer didn't set `summary`
