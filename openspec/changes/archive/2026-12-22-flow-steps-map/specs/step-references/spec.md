# Spec Delta

## MODIFIED Requirements

### Requirement: A reference must name something that will be there
When a flow is set or swept, each reference SHALL be refused, naming the flow, the step, the field and the rule,
when: an `{input}` names an input the flow doesn't declare; a `{step}` names no step of the flow; it names its own step
or one that isn't before it on the path from `start`; or that step's tool or actor doesn't declare the output named.

#### Scenario: An input the flow doesn't declare
- **WHEN** a flow's tool step has `with: {for: {input: delay}}` and the flow declares no `delay`
- **THEN** it is refused, naming the step, `with.for` and that the flow has no input `delay`

#### Scenario: A later step
- **WHEN** the step `pause`'s `with` names `{step: later, output: due}`, and `pause`'s `next` leads to `later`
- **THEN** it is refused, naming `pause` and that a reference names a step before it

#### Scenario: An actor step
- **WHEN** the step `pause`'s `with` names `{step: write, output: url}`, `write` is an actor step before it, and its
  performer, writer, declares only `pr`
- **THEN** it is refused, naming writer's outputs: pr

#### Scenario: An output the tool doesn't declare
- **WHEN** the step `again`'s `with` names `{step: pause, output: when}`, and `pause`, before it, is a `wait`
- **THEN** it is refused, naming `wait`'s outputs: for, due, resumed and early

## ADDED Requirements

### Requirement: A step's id is its key in the flow's steps
A step's id SHALL be its key in its flow's `steps`, following the actor name rule; keys being unique, no two steps
share one. A key that isn't a name SHALL be refused when the flow is set or swept, naming the flow and the rule, never
repeating the value. A step SHALL NOT also have an `id` field.

#### Scenario: A step's id
- **WHEN** a person sets a flow whose steps are `write` and `merged`, `merged` a wait
- **THEN** config holds the flow, and a reference names the wait as `{step: merged, output: <name>}`

#### Scenario: A key that isn't a name
- **WHEN** a person sets a flow whose step's key is `"Open PR"`
- **THEN** it is refused, naming the flow's steps and the name rule, without repeating `Open PR`

## REMOVED Requirements

### Requirement: A step may have an id
**Reason**: `steps` is a map keyed by step id, so every step has an id and two can't share one.
**Migration**: Write each step under its id as the key; a step's `id` field is refused with that fix.
