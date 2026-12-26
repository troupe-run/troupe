# step-tools Specification

## Purpose

Capability: `cap:actor-runners`, `cap:flows`, `cap:plugins`

Defines an agent's step tools: `Steps`, which reads back every earlier step of its performance, and `Output`, which
sets the outputs its actor declares; how an actor declares outputs, how they're checked when set and at the run's
end, how they're recorded, and how each kind of runner offers the tools.

## Requirements

### Requirement: Steps is offered to every agent in a performance
A runner that offers the step tools SHALL offer its agent `Steps`, whatever its actor declares. `Steps` SHALL need no
effect, and SHALL change nothing.

#### Scenario: A read-only actor
- **WHEN** a read-only actor runs on a runner that offers the step tools
- **THEN** its agent is offered `Steps`, and calling it changes no file

### Requirement: Steps lists every earlier step
`Steps()` SHALL list each earlier step of the performance, in the order they ran: its id and `#<seq>`, its kind
(`actor`, `tool` or `person`), its performer, tool or role, who did a person's step, its outcome, its exit, and each
input and output with its name, type and value as recorded. In a performance's first step it SHALL say there are no
earlier steps.

#### Scenario: A writer before a tester
- **WHEN** the step `write`, performed by writer, set `pr` to 12 and exited `done`, and tester's step calls `Steps()`
- **THEN** the result lists step `write` (`#1`), kind `actor`, performer `writer`, outcome `succeeded`, exit `done`,
  and the output `pr`, a number, 12

#### Scenario: A person's step before an agent's
- **WHEN** sam, who holds `editor`, did the step `review` for it with the exit `amend`, and `write`'s second visit
  calls `Steps()`
- **THEN** the result lists step `review` (`#2`) with role `editor`, done by sam, its outcome and exit `amend`; and
  for a person's step nobody did by its deadline, it says nobody did it

#### Scenario: A one-step performance
- **WHEN** an actor performed on its own calls `Steps()`
- **THEN** the result says there are no earlier steps, and isn't an error

### Requirement: Steps reads one step in full
`Steps(step: "<id>")` SHALL give the earlier step with that id, or the earlier step that ran `<seq>`th for `#<seq>`,
with its status, its exit, its changes' state for an actor step, and each input and output in full. Any other value
SHALL be an error result naming it and listing the earlier steps' ids and seqs.

#### Scenario: By id
- **WHEN** tester calls `Steps(step: "write")` after the step `write`
- **THEN** the result is step `write`, `#1`, with its outcome, its exit, its changes' state and its output `pr`

#### Scenario: A step that isn't earlier
- **WHEN** tester, the second step to run, calls `Steps(step: "#3")`
- **THEN** the result is an error naming `#3` and listing `write` (`#1`)

### Requirement: Steps cuts large values by named limits
Each value Steps returns SHALL be cut to a named limit, a smaller one for the list than for one step, each with its
default in one place, and the whole result to a named limit. A cut value SHALL say it was cut and name the
`step.json` file holding it whole.

#### Scenario: A long text output
- **WHEN** an earlier step's output `summary` is text longer than the list's value limit and an agent calls `Steps()`
- **THEN** the value shown is cut, and says the whole value is in that step's `step.json`

### Requirement: An actor may declare outputs
An actor MAY declare `outputs`: a map from an output's name, following the actor name rule, to a value type
declaration from `value-types`, with an optional `required` (default true) and `description`. A malformed
declaration SHALL be refused when the actor is set or swept, naming the actor, the output and the field.

#### Scenario: A number and an optional text
- **WHEN** a person sets writer's `outputs` to `{pr: {type: number}, summary: {type: text, required: false}}`
- **THEN** config holds writer with `pr`, a required number, and `summary`, an optional text

#### Scenario: A type that doesn't exist
- **WHEN** a person sets `actors.writer.outputs.pr.type=integer`
- **THEN** it is refused, naming `pr` and the types there are, and nothing is recorded

### Requirement: Output is offered when the actor declares outputs
A runner that offers the step tools SHALL offer `Output` exactly when the run's actor declares outputs. `Output`
SHALL need no effect.

#### Scenario: An actor with no outputs
- **WHEN** an actor that declares no outputs calls `Output("pr", 12)`
- **THEN** the result is an error saying there's no tool named `Output`

### Requirement: Output checks a value against its type when it's set
`Output(name, value)` SHALL take the value in its type's written form, or a JSON number for a number and a list of
labels for a choice of several, read in run start's zone, and check it against the output's declaration. A refused value, or a name the actor
doesn't declare, SHALL be an error result naming the output and what's valid, and the run SHALL go on.

#### Scenario: The wrong type
- **WHEN** writer declares `pr`, a number, and its agent calls `Output("pr", "twelve")`
- **THEN** the result is an error naming `pr` and the number form, and the agent can call it again

#### Scenario: An output not declared
- **WHEN** writer declares only `pr` and its agent calls `Output("url", "https://x")`
- **THEN** the result is an error naming `url` and that writer declares `pr`

### Requirement: The last value set wins
An output set more than once SHALL hold the last value accepted. A refused call SHALL leave the output as it was.

#### Scenario: Set twice
- **WHEN** an agent calls `Output("pr", 12)`, then `Output("pr", 13)`, then `Output("pr", "x")`
- **THEN** the run's outputs hold `pr` as 13

### Requirement: Outputs travel in the result and are checked at the run's end
A runner SHALL send the outputs set with its result. For an ok result, troupe SHALL check them as it checks `expect`:
an output the actor doesn't declare, a value its declaration refuses, or a required output missing SHALL fail the run,
naming the actor and the output.

#### Scenario: A required output not set
- **WHEN** writer declares `pr`, a required number, and its run's result is ok with no outputs
- **THEN** the run fails, saying writer didn't set output `pr`

#### Scenario: An optional output not set
- **WHEN** writer declares `summary`, optional, and its run succeeds without setting it
- **THEN** the run succeeds, with no `summary` recorded

### Requirement: A succeeded actor run records its outputs
When an actor that declares outputs has a run that succeeds, the run's end SHALL record the outputs set, as typed
values. A run that doesn't succeed SHALL record none.

#### Scenario: Recorded with the end
- **WHEN** writer sets `pr` to 12 and its run succeeds
- **THEN** its run's end records the output `pr`, a number, 12

### Requirement: An actor's outputs reach later steps
An actor step's recorded outputs SHALL be in the next step's brief, in the step's `step.json`, and in its folder's
`output.json`, the same file a tool's step has.

#### Scenario: The next step's brief
- **WHEN** the step `write`, performed by writer, succeeded having set `pr` to 12, and the step `review` is next
- **THEN** reviewer's direction names writer's output `pr` as 12, and `.troupe/performance/1-write/output.json` holds
  it

### Requirement: An actor with outputs needs a runner that offers the step tools
A perform or rehearsal of a step whose actor declares outputs, on a runner that doesn't offer the step tools, SHALL
be refused before anything is recorded, naming the actor and the runner.

#### Scenario: A rehearsal
- **WHEN** an actor that declares outputs is on a runner that doesn't offer the step tools, and a person runs
  `troupe perform <it> --rehearse`
- **THEN** it is refused, naming the actor and the runner, and nothing is recorded

### Requirement: An actor with outputs needs a machine whose zone can be named
A perform of a step whose actor declares outputs SHALL be refused with `environment.zone-unknown` before anything is
recorded when the machine's zone can't be named, since `Output` reads a value with no zone or offset in it.

#### Scenario: TZ set to something that isn't a zone
- **WHEN** `TZ` is `Mars/Olympus` and a person performs an actor that declares outputs
- **THEN** it is refused with `environment.zone-unknown`, and nothing is recorded

### Requirement: A runner that doesn't take the capability gets no outputs
When a run's runner doesn't take the `step-tools` capability at the handshake, run start SHALL carry no outputs, and
a run whose actor declares outputs SHALL end `could-not-start`, naming the runner.

#### Scenario: A runner without the capability
- **WHEN** an actor that declares outputs runs on a runner that answers initialize without `step-tools`
- **THEN** the run ends `could-not-start`, naming the runner and that it doesn't offer the step tools

### Requirement: troupe's own runners offer the step tools through the SDK
The Anthropic, OpenAI, Ollama and mistral.rs runners SHALL take the `step-tools` capability, offer `Steps`, `Output`
when outputs are declared, and `Finish` when run start carries exits, through the SDK's tools, list them in `init`,
and send the outputs set and the exit chosen with their result. The Claude Code runner SHALL offer the same tools
through its MCP server, and send what was chosen with its result.

#### Scenario: An Ollama run with outputs
- **WHEN** an actor declaring `pr` runs on the Ollama runner and its model calls `Output("pr", 12)`
- **THEN** `init` lists `Steps` and `Output`, and the result carries `pr` as 12

#### Scenario: A Claude Code run choosing an exit
- **WHEN** the step `review`, with exits `approve` and `amend`, runs on the Claude Code runner and its agent calls
  `Finish` with `{exit: approve, reason: "reads well"}`
- **THEN** `init` lists `Finish`, and the result carries the exit `approve` and its reason

### Requirement: Finish is offered at a step of several exits
A runner that offers the step tools SHALL offer its agent `Finish` when run start carries `exits`, and only then.
`Finish` SHALL take `exit`, one of run start's `exits`, and `reason`, text that isn't blank, and SHALL need no effect
and change no file. Its description SHALL name each exit, and say the call chooses how the step ends and the agent
should still finish its work and end its turn.

#### Scenario: Offered with its exits
- **WHEN** run start carries `exits` `approve`, `amend` and `reject`
- **THEN** the agent is offered `Finish`, whose `exit` is an enum of exactly `approve`, `amend` and `reject`

#### Scenario: Not offered at one exit
- **WHEN** run start carries no `exits`
- **THEN** the agent isn't offered `Finish`

### Requirement: Finish checks its call, and the last choice wins
A `Finish` call whose `exit` isn't one of the step's exits, or whose `reason` is missing or blank, SHALL be an error
result naming the exits it takes, and SHALL choose nothing. A valid call SHALL replace any choice made before it in
the same run part, and its result SHALL say which exit is now chosen.

#### Scenario: An exit the step doesn't have
- **WHEN** an agent calls `Finish` with `{exit: publish, reason: "done"}` at a step whose exits are `approve` and
  `amend`
- **THEN** the call's result is an error naming `approve` and `amend`, and nothing is chosen

#### Scenario: A second call
- **WHEN** an agent calls `Finish` with `approve`, then with `amend`, and its run ends ok
- **THEN** the result carries `amend`

### Requirement: The exit chosen comes from the run's last part
The exit a run takes SHALL be the one chosen in the run part that ends it, as its outputs are: a choice made before a
pause SHALL NOT carry over to the part after it. troupe SHALL check the result's exit at the run's end: an exit run
start didn't offer SHALL fail the run as a protocol violation.

#### Scenario: Chosen before a pause
- **WHEN** an agent calls `Finish` with `approve`, then `ask`, and after the answer ends its turn without calling
  `Finish` again
- **THEN** its run exits `failed` with reason `exit-not-chosen`
