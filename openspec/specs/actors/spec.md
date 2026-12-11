# actors Specification

## Purpose

Capability: `cap:actors`, `cap:config`

Defines the actor, config's first kind: what an actor holds, how a change to one is checked when its runner
isn't installed, what its runs do when their context fills, and which roles approve its runs, in order.

## Requirements

### Requirement: An actor is defined by its runner, options, effect check and character
An actor SHALL have a `runner` (required), `options` (an object, default empty), an optional `effects` (what its runs
may change, spec: effects), `expect` (required: theatre-relative paths the run must create or change, where an empty
list means no file has to change), an optional `character` (text), an optional `workspace`: `worktree` (the
default when it's absent) or `theatre`, and optional `runtime` and `model` (spec: runtimes). Its name SHALL match
the client protocol's actor-name pattern.

#### Scenario: An actor with no effect check written
- **WHEN** a person sets only `actors.tester.runner`
- **THEN** it is refused, saying `expect` is required and that `[]` means no file has to change

#### Scenario: An effect check path outside the theatre
- **WHEN** a person sets `actors.tester.expect` to `["../elsewhere.txt"]`
- **THEN** it is refused, naming the path

#### Scenario: An actor name that doesn't fit
- **WHEN** a person sets `actors.Tester.runner`
- **THEN** it is refused, naming the name and the pattern

#### Scenario: Running in place
- **WHEN** a person runs `troupe config set actors.tester.workspace=theatre`
- **THEN** `tester`'s runs work in the theatre

#### Scenario: A workspace that doesn't exist
- **WHEN** a person sets `actors.tester.workspace` to `sandbox`
- **THEN** it is refused, naming the path, `sandbox`, and the accepted values `worktree` and `theatre`

#### Scenario: An effect the actor schema doesn't define
- **WHEN** a person sets `actors.tester.effects.network`
- **THEN** it is refused, naming the path and the effects `write`, `delete` and `move`

#### Scenario: An actor on a runtime
- **WHEN** a person runs `troupe config set actors.tester.runner=scripted actors.tester.expect=[]
  actors.tester.runtime=ollama actors.tester.model=llama3.2`
- **THEN** `tester`'s runs use the runtime `ollama` with the model `llama3.2`

### Requirement: A change to an actor on a runner that isn't installed is refused
A change that leaves an actor on a runner that troupe knows but isn't installed, and sets or unsets anything under that
actor, SHALL be refused with `runner.not-installed`, recording nothing, since its options can't be checked. The error
SHALL name the actor's path, the runner and its extra. Removing the actor whole, or moving it to an installed runner,
SHALL NOT be refused for this.

#### Scenario: Defining an actor on an uninstalled runner
- **WHEN** a person runs `troupe config set actors.lead.runner=example` and the `example` runner, whose extra is
  `example`, isn't installed
- **THEN** it is refused with `runner.not-installed`, naming `actors.lead.runner`, `example` and
  `troupe-run[example]`
- **AND** nothing is recorded

#### Scenario: Changing an existing actor's character
- **WHEN** `lead` is on the `example` runner, which isn't installed, and a person sets `actors.lead.character`
- **THEN** it is refused with `runner.not-installed`, and nothing is recorded

#### Scenario: Removing the actor
- **WHEN** `lead` is on the `example` runner, which isn't installed, and a person runs `troupe config unset
  actors.lead`
- **THEN** the change is recorded

#### Scenario: Moving the actor to an installed runner
- **WHEN** `lead` is on the `example` runner, which isn't installed, and a person sets `actors.lead.runner=scripted`
  and unsets `actors.lead.options`
- **THEN** the change is checked against the scripted runner's options schema, and recorded when it passes

### Requirement: Another actor's uninstalled runner doesn't block config
When config is checked whole, for a change to something else or a merge, an actor whose runner troupe knows but isn't
installed SHALL be checked against the actor schema and the effects rules, and its options SHALL be left unchecked
rather than refused. Its options are checked when it is next changed or performed where its runner is installed.

#### Scenario: Changing another actor
- **WHEN** `lead` is on the `example` runner, which isn't installed, and a person sets `actors.tester.runner=scripted`
- **THEN** the change is recorded

#### Scenario: A merge on a machine without the runner
- **WHEN** two branches' config streams are merged where `lead`'s `example` runner isn't installed, and one branch
  changed `lead`'s options
- **THEN** the merge isn't in conflict for `lead`'s options, and performing `lead` there is refused with
  `runner.not-installed`

#### Scenario: The actor's effects are still checked
- **WHEN** `lead` is on the `example` runner, which isn't installed, one branch expects `docs/a.md` while `lead` may
  write `docs/**`, and another narrows its writes to `out/**`, and they are merged
- **THEN** the merge is in conflict, naming `lead` and that an `expect` item, by its position, isn't covered by any
  effect

### Requirement: An actor says what its runs do when the context fills
An actor MAY have `onContextFull`: `fail` or `compact`. `fail`, the default when it's absent, ends a run whose
engine's context fills. `compact` lets the run compact its conversation and carry on. Any other value SHALL be refused
when it's set, naming the path and the accepted values, as for every value the actor schema refuses.

#### Scenario: An actor that opts in
- **WHEN** a person runs `troupe config set actors.tester.onContextFull=compact`
- **THEN** it is recorded, and `tester`'s actor config has `onContextFull` `compact`

#### Scenario: An actor that says nothing
- **WHEN** an actor has no `onContextFull`
- **THEN** its runs are treated as `fail`, unless policy says otherwise

#### Scenario: A value that isn't one of the two
- **WHEN** a person sets `actors.tester.onContextFull` to `summarise`
- **THEN** it is refused, naming the path and the accepted values `fail` and `compact`
- **AND** nothing is recorded

### Requirement: An actor's approvers are an ordered list of roles
An actor MAY have `approvers`, a list of role names, tried in order at its runs' gate (spec: gates). When it's absent,
its runs SHALL use the built-in default, `[troupe, director]`. Until roles config exists, a name SHALL be `troupe` or
`director`, and any other SHALL be refused, naming the path and the two, and repeating no part of the refused
value (as for every value its shape refuses).

#### Scenario: No approvers set
- **WHEN** an actor has no `approvers`
- **THEN** its runs' approvers are `troupe`, then `director`

#### Scenario: An actor whose runs wait for a person
- **WHEN** a person runs `troupe config set 'actors.tester.approvers=["director"]'`
- **THEN** it is recorded, and `tester`'s actor config has approvers `director`

#### Scenario: A role that doesn't exist yet
- **WHEN** a person sets `actors.tester.approvers` to `["reviewer"]`
- **THEN** it is refused with `config.invalid`, naming the path, `troupe` and `director`, and not `reviewer`
- **AND** nothing is recorded

### Requirement: An approvers list always ends with a person
An approvers list SHALL end in a role a person can hold, which until roles config is `director`, and `troupe` SHALL
come only first. An empty list, and a list naming a role twice, SHALL be refused. Each refusal SHALL name the path
and say what a valid list is.

#### Scenario: troupe alone
- **WHEN** a person sets `actors.tester.approvers` to `["troupe"]`
- **THEN** it is refused with `config.invalid`, saying the last approver must be a role a person can hold, such as
  `director`

#### Scenario: troupe after a person
- **WHEN** a person sets `actors.tester.approvers` to `["director", "troupe"]`
- **THEN** it is refused, saying `troupe` can come only first

#### Scenario: An empty list
- **WHEN** a person sets `actors.tester.approvers` to `[]`
- **THEN** it is refused, saying a list needs a role a person can hold, and that unsetting it gives the default

#### Scenario: A role twice
- **WHEN** a person sets `actors.tester.approvers` to `["director", "director"]`
- **THEN** it is refused, naming `director`

#### Scenario: A hand edit to the same
- **WHEN** a person writes `approvers: [troupe]` into `.troupe/actors/tester.yaml` and runs any command that uses
  config
- **THEN** the sweep refuses the file, naming it and the rule, and nothing is recorded

### Requirement: An actor that works in place has no approvers
An actor whose `workspace` is `theatre` SHALL NOT have `approvers`, since its work lands as it's made. Setting both
SHALL be refused, naming both paths.

#### Scenario: Approvers on an actor in place
- **WHEN** `actors.tester.workspace` is `theatre` and a person sets `actors.tester.approvers` to `["director"]`
- **THEN** it is refused with `config.invalid`, naming `actors.tester.approvers` and `actors.tester.workspace`
- **AND** nothing is recorded

### Requirement: An actor lists the pausing tools it's offered mid-step
An actor MAY have `tools`: a list of tool names, each at most once, that its runs are offered to call mid-step. With
no list, its runs SHALL be offered no pausing tool. In this release `wait`, `wait-until` and `ask` can be listed.

#### Scenario: A tester that can wait
- **WHEN** a person sets `actors.tester.tools` to `[wait]`
- **THEN** `tester`'s runs are offered `wait` mid-step, and not `wait-until`

#### Scenario: A writer that can ask
- **WHEN** a person sets `actors.writer.tools` to `[ask]`
- **THEN** `writer`'s runs are offered `ask` mid-step

#### Scenario: No list
- **WHEN** an actor has no `tools`
- **THEN** its runs are offered no pausing tool

### Requirement: An actor's tools list is checked when it's set
Setting an actor's `tools` SHALL be refused, recording nothing, for a name troupe has no tool for, one that can't be
called mid-step yet, or a name listed twice. The refusal SHALL name the path, the name and the tools that can be
listed.

#### Scenario: A tool troupe doesn't have
- **WHEN** a person sets `actors.tester.tools` to `[run]`
- **THEN** it is refused, naming `actors.tester.tools`, `run`, and `wait`, `wait-until` and `ask`

#### Scenario: A tool that can't be called mid-step yet
- **WHEN** a person sets `actors.tester.tools` to `[wait-for]`
- **THEN** it is refused, saying `wait-for` can't be called mid-step yet and naming `wait`, `wait-until` and `ask`

#### Scenario: A tool listed twice
- **WHEN** a person sets `actors.tester.tools` to `[wait, wait]`
- **THEN** it is refused, naming `wait` as listed twice

### Requirement: An actor offered tools runs on a runner that can resume
Performing an actor that is offered a pausing tool, on a runner that can't resume, SHALL be refused before anything
is recorded, by `perform` and by `perform --rehearse`, with `actor.cannot-pause`, naming the actor, its runner and the
tools.

#### Scenario: A Claude Code actor offered wait
- **WHEN** `reviewer` runs on `claude-code`, lists `tools: [wait]`, and a person runs `troupe perform reviewer
  --rehearse`
- **THEN** it isn't refused, since the Claude Code runner can resume

#### Scenario: An actor offered wait on a runner that can't resume
- **WHEN** `reviewer` runs on a runner that doesn't accept `resume`, lists `tools: [wait]`, and a person runs
  `troupe perform reviewer --rehearse`
- **THEN** it is refused with `actor.cannot-pause`, naming `reviewer`, its runner and `wait`, and nothing is recorded

#### Scenario: The same actor in a flow step that lists no tools
- **WHEN** a flow's step names `reviewer` and sets `tools: []`
- **THEN** performing the flow isn't refused for `reviewer`'s tools

### Requirement: An actor sets the role and limit of the questions its agent asks
An actor MAY have `questions`: `to`, the role its agent's questions go to; `timeout`, a duration longer than zero or
`never`; and `onTimeout`, `recommendation` or `fail`. Each SHALL override the theatre's setting of the same name for
the questions its agent asks mid-step, and none of them SHALL apply to a flow's `ask` step.

#### Scenario: Setting an actor's limit
- **WHEN** a person runs `troupe config set actors.writer.questions.timeout=2d`
- **THEN** config's `actors.writer.questions.timeout` is `2d`, and writer's questions have that limit

#### Scenario: A flow's ask step isn't the actor's
- **WHEN** writer's actor sets `questions.timeout` to `2d`, and a flow's `ask` step after writer has no `timeout`
- **THEN** the `ask` step's question takes the theatre's limit, not writer's

### Requirement: An actor offered ask runs on a runner that can resume
Performing an actor offered `ask` on a runner that can't resume SHALL be refused before anything is recorded, by
`perform` and `perform --rehearse`, with `actor.cannot-pause`, as for any pausing tool.

#### Scenario: An actor offered ask on a runner that can't resume
- **WHEN** `reviewer` runs on a runner that can't resume, lists `tools: [ask]`, and a person runs `troupe perform
  reviewer --rehearse`
- **THEN** it is refused with `actor.cannot-pause`, naming `reviewer`, its runner and `ask`, and nothing is recorded

#### Scenario: A Claude Code actor offered ask
- **WHEN** `reviewer` runs on `claude-code`, which can resume, lists `tools: [ask]`, and a person runs `troupe perform
  reviewer --rehearse`
- **THEN** it isn't refused: its agent is offered `ask` as on any runner that can resume

### Requirement: An actor names the variables its runs pass through
An actor MAY have `env`, a list of at most 64 environment variable names, each unique, that its runs pass from
`perform`'s environment to its runner and so to the runner's tools (spec: run-runtime). Absent means the actor sets no
list; `[]` sets an empty one. A name SHALL match `^[A-Za-z_][A-Za-z0-9_]{0,127}$`, and any other SHALL be refused when
it's set, naming the path, as for every value the actor schema refuses. It SHALL hold names only, never values.

#### Scenario: An actor that passes its virtualenv and a token
- **WHEN** a person runs `troupe config set 'actors.tester.env=["VIRTUAL_ENV","GITHUB_TOKEN"]'`
- **THEN** it is recorded, and `tester`'s actor config has `env` `VIRTUAL_ENV`, `GITHUB_TOKEN`

#### Scenario: A malformed name
- **WHEN** a person sets `actors.tester.env` to `["GITHUB-TOKEN"]`
- **THEN** it is refused with `config.invalid`, naming the path
- **AND** nothing is recorded

#### Scenario: A value rather than a name
- **WHEN** a person sets `actors.tester.env` to `["GITHUB_TOKEN=abc123"]`
- **THEN** it is refused with `config.invalid`, naming the path, and repeating no part of the refused value

### Requirement: An actor's env item may say whether its value is masked
An item of an actor's `env` MAY be `{name, mask}`, both required and nothing else, instead of a name. `mask: false`
SHALL pass that variable's value unmasked (spec: run-runtime); `mask: true` SHALL be the same as the name alone.

#### Scenario: A name listed with mask: false
- **WHEN** a person sets `actors.tester.env` to `[{"name": "CI", "mask": false}, "GITHUB_TOKEN"]`
- **THEN** it is recorded, and `tester`'s actor config has `env` with `CI` listed with `mask: false`, and
  `GITHUB_TOKEN`

#### Scenario: An item with a value
- **WHEN** a person sets `actors.tester.env` to `[{"name": "CI", "mask": false, "value": "s3cret-value"}]`
- **THEN** it is refused with `config.invalid`, naming the path, and repeating no part of the refused value
