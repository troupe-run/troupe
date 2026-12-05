# tools Specification

## Purpose

Capability: `cap:flows`, `cap:protocol`, `cap:plugins`

Defines tools, mechanical capabilities troupe runs itself: the published contract that declares each tool's typed
inputs and outputs and whether it pauses, the tool names, a flow's tool steps and how they're checked and run, and
the `wait` tool.

## Requirements

### Requirement: The tool contract is a published schema
`protocol/schemas/tool/declaration.schema.json` SHALL define a tool's declaration: its name, a description, its
inputs and outputs (each a name, a description, whether it's required and a type declaration from `value-types`),
and whether calling it pauses. It SHALL be strict, like every protocol schema.

#### Scenario: A declaration validates
- **WHEN** the declaration of `wait` is checked against the schema
- **THEN** it validates

#### Scenario: A malformed declaration
- **WHEN** a declaration gives an input whose type is `boolean`
- **THEN** the schema refuses it

### Requirement: The built-in tools are declared in the contract's shape
Each tool troupe has SHALL be declared as data in the contract's shape, the same shape a plugin's tool will use, and
troupe SHALL read a tool's inputs, outputs and whether it pauses only from its declaration.

#### Scenario: wait's declaration
- **WHEN** troupe reads the declaration of `wait`
- **THEN** it has one required input, `for`, a duration, and it pauses

### Requirement: There are four tool names
A tool's name SHALL be one of `wait`, `wait-until`, `ask` and `wait-for`. Any other name SHALL be refused, naming
the four. Of the four, `wait` alone SHALL be available: a step naming another SHALL be refused, saying it isn't
available yet and naming the tools that are.

#### Scenario: A tool that doesn't exist
- **WHEN** a person sets a flow whose step is `tool: run`
- **THEN** it is refused, saying there's no tool named `run` and that tools are wait, wait-until, ask and wait-for

#### Scenario: A tool not built yet
- **WHEN** a person sets a flow whose step is `tool: ask`
- **THEN** it is refused, saying `ask` isn't available yet and that `wait` is

### Requirement: A step names an actor or a tool
A flow's step SHALL name exactly one of `actor` or `tool`. A tool step's inputs SHALL be in `with`, a map from input
name to its value as written. A tool step SHALL NOT have `direction` or `approvers`. A step breaking any of these
SHALL be refused, naming the flow, the step and the rule.

#### Scenario: A flow with a tool step
- **WHEN** a person sets the flow `review` with steps writer, `{tool: wait, with: {for: 10m}}`, reviewer
- **THEN** config holds the flow with three steps, the second a tool step

#### Scenario: Both actor and tool
- **WHEN** a person sets a flow whose step has both `actor: writer` and `tool: wait`
- **THEN** it is refused, naming the step and that a step names exactly one of actor or tool

#### Scenario: Approvers on a tool step
- **WHEN** a person sets a flow whose tool step has `approvers: [director]`
- **THEN** it is refused, naming the step and that a tool step reaches no gate

### Requirement: A tool step's inputs are checked when the flow is set or swept
When a flow is set, or a hand edit is swept, each tool step's `with` SHALL be checked against its tool's
declaration: an input it doesn't declare, a required input that's missing, and a value its type refuses SHALL each
be refused, naming the flow, the step, the field and what's valid, never repeating the value (spec: config, "A
refused config value is repeated nowhere"). Nothing SHALL be recorded.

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

### Requirement: A tool step is a run with no runner
A tool step SHALL be a run of its own, recorded from its start to its end like an actor's, that troupe runs itself:
with no runner, stage or worktree. Its start SHALL name the tool and its inputs as typed values, not an actor. It
SHALL change no files, and SHALL reach no gate.

#### Scenario: A tool step's run
- **WHEN** a flow's step 2 is `wait` for `0s` and the performance runs it
- **THEN** step 2's run records a start naming `wait` and `for` as 0 seconds, and an end, with no runner, worktree
  or gate

### Requirement: A tool step's output is its brief
A tool step's end SHALL record its output as typed values, as its declaration's outputs say. The next step SHALL be
told it as the step before's brief, naming the tool, its inputs and its output. Its history in later steps'
worktrees SHALL be `.troupe/performance/<n>-<tool>/`, with `brief.md`, `output.json` (its output as recorded) and
`log.md`.

#### Scenario: The step after a wait
- **WHEN** step 2 waited 10m and step 3, reviewer, starts
- **THEN** reviewer's direction tells it the step before was `wait` for 10m, when it was due and when it carried on

#### Scenario: Reading a wait's output
- **WHEN** step 3 reads `.troupe/performance/2-wait/output.json`
- **THEN** it reads the wait's output as recorded, its values typed

### Requirement: wait waits for a duration
`wait` SHALL take one input, `for`, a duration in `value-types`' form (`90s`, `10m`, `1h30m`, `2d`), with no upper
limit. It SHALL pause until the instant its run started plus `for`. A wait of `0s` is due at once and SHALL carry on
without pausing.

#### Scenario: A long wait
- **WHEN** a person sets a flow whose step is `{tool: wait, with: {for: 30d}}`
- **THEN** config holds it

#### Scenario: A wait that's due at once
- **WHEN** a flow's step is `{tool: wait, with: {for: 0s}}`
- **THEN** the step ends without a pause, and the next step starts

### Requirement: wait's output says when it was due and when it carried on
`wait`'s output SHALL be `for` (the duration), `due` (the datetime it was due) and `resumed` (the datetime it carried
on), and `early`: `yes` when someone cut it short, `no` otherwise.

#### Scenario: A wait cut short
- **WHEN** a wait due at 14:32 is resumed with `--now` at 14:25
- **THEN** its output's `due` is 14:32, `resumed` 14:25 and `early` `yes`

### Requirement: Rehearsing a flow shows its tool steps
A rehearsal of a flow SHALL show each tool step with its tool and its inputs as typed values, beside its actor steps,
and SHALL record nothing.

#### Scenario: Rehearsing a flow with a wait
- **WHEN** a person rehearses the flow writer, wait 10m, reviewer
- **THEN** it shows step 2 as `wait` with `for` 10m, and nothing is recorded

### Requirement: A run's start names an actor or a tool
A run's start SHALL name exactly one of an actor, with its runner, stage, effect check, direction and workspace, or a
tool, with its inputs as typed values. A start naming both, or neither, SHALL NOT validate.

#### Scenario: A tool's run's start
- **WHEN** a flow's wait step starts
- **THEN** its run's start names the tool `wait` and its input `for` as a duration, its step and the config version,
  and no actor, runner, stage or workspace

#### Scenario: A start naming both
- **WHEN** a run's start payload names an actor and a tool
- **THEN** it doesn't validate against the run's start schema
