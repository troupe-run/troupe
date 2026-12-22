## MODIFIED Requirements

### Requirement: A reference must name something that will be there
When a flow is set or swept, each reference SHALL be refused, naming the flow, the step, the field and the rule,
when: an `{input}` names an input the flow doesn't declare; a `{step}` names no step of the flow; it names its own step
or one that isn't on every path from `start` to it; a path from that step to it leaves it by `failed` or `timeout`,
after which it has no outputs; or that step's tool or actor doesn't declare the output named.

#### Scenario: An input the flow doesn't declare
- **WHEN** a flow's tool step has `with: {for: {input: delay}}` and the flow declares no `delay`
- **THEN** it is refused, naming the step, `with.for` and that the flow has no input `delay`

#### Scenario: A later step
- **WHEN** the step `pause`'s `with` names `{step: later, output: due}`, and `pause`'s `next` leads to `later`
- **THEN** it is refused, naming `pause` and that a reference names a step before it

#### Scenario: A step on one branch only
- **WHEN** the step `publish`'s `with` names `{step: fix, output: notes}`, and `fix` is reached only by `review`'s
  `amend`, while `review`'s `approve` goes straight on to `publish`
- **THEN** it is refused, naming `publish`, `fix`, and that `fix` isn't on every path from `start` to `publish`

#### Scenario: A step left by failed
- **WHEN** the step `report`'s `with` names `{step: test, output: count}`, and `test` has `next: {done: report,
  failed: report}`
- **THEN** it is refused, naming `report`, `test`, and that `test`'s `failed` exit reaches `report` without its
  outputs

#### Scenario: An actor step
- **WHEN** the step `pause`'s `with` names `{step: write, output: url}`, `write` is an actor step before it, and its
  performer, writer, declares only `pr`
- **THEN** it is refused, naming writer's outputs: pr

#### Scenario: An output the tool doesn't declare
- **WHEN** the step `again`'s `with` names `{step: pause, output: when}`, and `pause`, before it, is a `wait`
- **THEN** it is refused, naming `wait`'s outputs: for, due, resumed and early
