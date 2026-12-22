# step-references Specification

## Purpose

Capability: `cap:flows`, `cap:config`, `cap:cli`

Defines how a flow's steps get their values: a flow's typed inputs and how a performance is given them, step ids,
and references in a tool step's `with` to a performance's input or an earlier step's output, how they're checked
when a flow is set or swept, and how they're resolved when their step starts.

## Requirements

### Requirement: A step may have an id
A flow's step, an actor's or a tool's, MAY have an `id`. An id SHALL follow the actor name rule, and no two steps of a
flow SHALL have the same id. A step breaking either SHALL be refused when the flow is set or swept, naming the flow
and the steps, never repeating a value that isn't a name.

#### Scenario: A step with an id
- **WHEN** a person sets a flow whose second step is `{id: merged, tool: wait, with: {for: 10m}}`
- **THEN** config holds the flow, its second step with the id `merged`

#### Scenario: Two steps with one id
- **WHEN** a person sets a flow whose steps 1 and 3 both have `id: check`
- **THEN** it is refused, naming steps 1 and 3 and that a step's id is unique in its flow, and nothing is recorded

#### Scenario: An id that isn't a name
- **WHEN** a person sets a flow whose step has `id: "Open PR"`
- **THEN** it is refused, naming the step and the name rule

### Requirement: A flow may declare typed inputs
A flow MAY have `inputs`, a map from an input's name to a type declaration from `value-types`. An input's name SHALL
follow the actor name rule. Every declared input SHALL be required when the flow is performed. A malformed
declaration SHALL be refused when the flow is set or swept, naming the flow, the input and the declaration's field.

#### Scenario: A flow with an input
- **WHEN** a person runs `troupe config set flows.release.inputs.pr.type=number`
- **THEN** config holds the flow `release` with the input `pr`, a number

#### Scenario: A type that doesn't exist
- **WHEN** a person sets a flow input whose declaration is `{type: boolean}`
- **THEN** it is refused, naming the input and the eight types, and nothing is recorded

#### Scenario: A malformed declaration swept
- **WHEN** a person edits a flow's file so an input's declaration has `min` above `max`, and runs a command that
  sweeps
- **THEN** the sweep refuses it as setting it would, naming the input, and config keeps the flow as it was

### Requirement: Perform takes a flow's inputs by name
`troupe perform <flow>` SHALL take `--input <name>=<value>`, once for each input the flow declares, the name up to
the first `=`. Each value SHALL be parsed by its input's declaration, as `value-types` parses a value given as text,
when the perform starts. A choice that takes several SHALL take `--input` once for each label, since a label may hold
a comma.

#### Scenario: A flow performed with its input
- **WHEN** the flow `release` declares `pr`, a number, and a person runs `troupe perform release --input pr=12`
- **THEN** the performance starts with `pr` as the number 12

#### Scenario: Several labels
- **WHEN** a flow declares `areas`, a choice of `cli`, `docs` and `core` that takes several, and a person performs it
  with `--input areas=docs --input areas=cli`
- **THEN** the performance starts with `areas` as `cli` and `docs`, in the declaration's order

### Requirement: A missing or malformed input is refused before anything is recorded
A perform SHALL be refused, recording nothing, when a declared input isn't given, an input the flow doesn't declare
is given, an input that isn't a choice of several is given twice, a value has no `=`, or a value its type refuses is
given. The refusal SHALL name the input and its type, but one with no `=` SHALL be named by its position, and it SHALL
NOT repeat a refused value. A rehearsal SHALL check inputs the same way.

#### Scenario: A missing input
- **WHEN** a person runs `troupe perform release` and `release` declares `pr`, a number
- **THEN** it is refused, naming `pr` as required and its type, a number, and no performance is recorded

#### Scenario: A malformed input
- **WHEN** a person runs `troupe perform release --input pr=twelve`
- **THEN** it is refused, naming `pr` and the number form, without `twelve`, and no performance is recorded

#### Scenario: An input with no `=`
- **WHEN** a person runs `troupe perform release --input pr=12 --input <canary>`
- **THEN** it is refused with `usage.invalid-value`, exiting 2, naming `--input 2` as giving no value, with its details
  naming `perform` and `--input 2` and holding no value, the canary nowhere in the error, and no performance is
  recorded

#### Scenario: An input the flow doesn't declare
- **WHEN** a person runs `troupe perform release --input pr=12 --input branch=main`
- **THEN** it is refused, naming `branch` and that `release` takes `pr`

#### Scenario: An input given twice
- **WHEN** a person runs `troupe perform release --input pr=12 --input pr=13`
- **THEN** it is refused, naming `pr` as given twice

#### Scenario: A rehearsal with a missing input
- **WHEN** a person runs `troupe perform release --rehearse` without `--input pr=...`
- **THEN** it is refused as the perform would be, and nothing is recorded

### Requirement: Only a flow takes inputs
`--input` given when performing an actor SHALL be refused, naming the actor and that only a flow takes inputs, and
nothing SHALL be recorded.

#### Scenario: An input for an actor
- **WHEN** a person runs `troupe perform tester --input pr=12`
- **THEN** it is refused, saying only a flow takes inputs, and no performance is recorded

### Requirement: A tool step's input can be a reference
A value in a tool step's `with` SHALL be written as before (a string or a number), or a reference: exactly
`{input: <name>}` or exactly `{step: <id>, output: <name>}`. A reference SHALL take a whole value; a string is never
read as a template. Any other object SHALL be refused, naming the step, the field and the two forms.

#### Scenario: A reference to an input
- **WHEN** a flow declares `delay`, a duration, and its step is `{tool: wait, with: {for: {input: delay}}}`
- **THEN** config holds the flow

#### Scenario: A template is a string
- **WHEN** a flow's wait step has `with: {for: "${delay}"}`
- **THEN** it is refused as a duration in the wrong form, as any other string would be

#### Scenario: An object that isn't a reference
- **WHEN** a flow's tool step has `with: {for: {input: delay, step: check}}`
- **THEN** it is refused, naming the step, `with.for` and the two forms a reference takes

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

### Requirement: A reference's type must fit the input it fills
When a flow is set or swept, a reference SHALL be refused, naming the step, the field, the type it gives and the type
the input takes, unless both are the same type. A choice SHALL also fit only when every label the source can give is
one the input takes, and a source that takes several only fills an input that takes several.

#### Scenario: The wrong type
- **WHEN** a flow declares `delay`, a number, and its wait step has `with: {for: {input: delay}}`
- **THEN** it is refused, naming `with.for`, that `delay` is a number and that `for` takes a duration

#### Scenario: An earlier step's output that fits
- **WHEN** step 1, id `first`, is a wait, and step 2 is a wait with `with: {for: {step: first, output: for}}`
- **THEN** config holds the flow

### Requirement: A reference is resolved when its step starts
A reference SHALL be resolved when its step's run starts: an `{input}` from the inputs the performance's start
recorded, a `{step}` from the output that step's run's end recorded. Resuming a performance SHALL resolve them from
the same records. The run's start SHALL record the resolved values as its typed inputs.

#### Scenario: A wait that waits as long as the input says
- **WHEN** the flow declares `delay`, a duration, step 1 is `{tool: wait, with: {for: {input: delay}}}`, and a person
  performs it with `--input delay=0s`
- **THEN** step 1's run start records `for` as 0 seconds, and the step ends without a pause

#### Scenario: A step's output carried into the next
- **WHEN** step 1, id `first`, waits `0s`, and step 2 is a wait with `with: {for: {step: first, output: for}}`
- **THEN** step 2's run start records `for` as 0 seconds, the value step 1's end recorded

### Requirement: A resolved value is checked against the input it fills
A resolved value SHALL be checked against the tool input's declaration, its bounds included. A performance input
outside them SHALL refuse the perform before anything is recorded, naming the input, the step and the bound. An
earlier step's output outside them SHALL end the step's run `could-not-start`, naming the reference and the bound,
and the flow SHALL stop as for any step that doesn't succeed.

#### Scenario: An input outside a tool's bounds
- **WHEN** a tool step's input takes a duration of at most `1h`, is filled by `{input: delay}`, and a person performs
  the flow with `--input delay=2h`
- **THEN** the perform is refused, naming `delay`, the step and the bound `1h`, and nothing is recorded

#### Scenario: An output outside a tool's bounds
- **WHEN** a tool step's input takes a duration of at most `1h`, and the earlier step it names recorded `2h`
- **THEN** the step's run ends `could-not-start`, naming the reference and the bound, and the performance stops

### Requirement: A reference counts as a given input
When a tool step's inputs are checked against its tool's declaration, a reference SHALL count as given, so a required
input filled by one isn't missing. It SHALL be checked by this spec's rules, not parsed as a value written in place.

#### Scenario: A required input filled by a reference
- **WHEN** a person sets a flow declaring `delay`, a duration, whose step is `{tool: wait, with: {for: {input: delay}}}`
- **THEN** it isn't refused as missing `with.for`, and config holds the flow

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
