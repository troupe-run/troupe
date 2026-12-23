# tools Specification

## Purpose

Capability: `cap:flows`, `cap:protocol`, `cap:plugins`

Defines tools, mechanical capabilities troupe runs itself: the published contract that declares each tool's typed
inputs and outputs and whether it pauses, the tool names, a flow's tool steps and how they're checked and run, and
the `wait` tool.

## Requirements

### Requirement: The tool contract is a published schema
`protocol/schemas/tool/declaration.schema.json` SHALL define a tool's declaration: its name, a description, its
inputs and outputs, and whether calling it pauses. Each input and output SHALL have a name, a description, whether
it's required, and either a type (typed) or a schema (shaped), never both. A type SHALL be a declaration from
`value-types`, or a list of two or more whose written forms don't overlap, meaning a value of any one of them. It SHALL
be strict, like every protocol schema.

#### Scenario: A declaration validates
- **WHEN** the declarations of `wait`, `wait-until` and `ask` are checked against the schema
- **THEN** they validate

#### Scenario: A malformed declaration
- **WHEN** a declaration gives an input whose type is `boolean`
- **THEN** the schema refuses it

#### Scenario: A list of one type
- **WHEN** a declaration gives an input whose type is a list holding only `{"type": "time"}`
- **THEN** the schema refuses it, since one type is written as itself

#### Scenario: A field both typed and shaped
- **WHEN** a declaration's input has both `value` and `shape`
- **THEN** the schema refuses it

### Requirement: The built-in tools are declared in the contract's shape
Each tool troupe has SHALL be declared as data in the contract's shape, the same shape a plugin's tool will use, and
troupe SHALL read a tool's inputs, outputs and whether it pauses only from its declaration.

#### Scenario: wait's declaration
- **WHEN** troupe reads the declaration of `wait`
- **THEN** it has one required input, `for`, a duration, and it pauses

#### Scenario: wait-until's declaration
- **WHEN** troupe reads the declaration of `wait-until`
- **THEN** it has a required input `until`, a time or a datetime, and an optional input `zone`, a zone, and it pauses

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
- **THEN** it is refused, naming the step and that a step has no approvers: an approval is a step whose exits are its
  outcomes

#### Scenario: A tool step whose input is a reference
- **WHEN** a person sets a flow declaring `delay`, a duration, with the step `{tool: wait, with: {for: {input: delay}}}`
- **THEN** config holds the flow, the step's `for` a reference to the input `delay`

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

### Requirement: A tool step is a run with no runner
A tool step SHALL be a run of its own, recorded from its start to its end like an actor's, that troupe runs itself:
with no runner, stage or worktree. Its start SHALL name the tool and its inputs as recorded values (typed, or shaped
by their schema), not an actor. It SHALL change no files.

#### Scenario: A tool step's run
- **WHEN** a flow's step 2 is `wait` for `0s` and the performance runs it
- **THEN** step 2's run records a start naming `wait` and `for` as 0 seconds, and an end, with no runner or worktree

#### Scenario: An ask step's run
- **WHEN** a flow's step 1 is `ask` and the performance runs it
- **THEN** step 1's run records a start naming `ask` and its headline and answer type as shaped values, with no
  runner or worktree

### Requirement: A tool step's output is its brief
A tool step's end SHALL record its output as its declaration's outputs say, each a typed or shaped value. The next
step SHALL be told it as the step before's brief, naming the step, the tool, its inputs and its output. Its history in
later steps' worktrees SHALL be `.troupe/performance/<seq>-<step id>/`, with `brief.md`, `output.json` (its output as
recorded) and `log.md`, and, for an `ask`, `question.json` (the question as recorded).

#### Scenario: The step after a wait
- **WHEN** the step `pause` waited 10m and the step `review`, performed by reviewer, starts after it
- **THEN** reviewer's direction tells it the step before was `pause`, a `wait` for 10m, when it was due and when it
  carried on

#### Scenario: Reading a wait's output
- **WHEN** the step `review`, run after `write` and `pause`, reads `.troupe/performance/2-pause/output.json`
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
A rehearsal of a flow SHALL show each tool step with its tool, its step id when it has one, and its inputs as every
surface reads them (an ask's answer as its type, with a choice's options), beside its actor steps, with what the step
would resolve as it starts: an input reference's value, an earlier step's output reference as what it names, an ask's
role and time limit, and a wait-for's source, endpoint, repository and time limit. It SHALL record nothing.

#### Scenario: Rehearsing a flow with a wait
- **WHEN** a person rehearses the flow writer, wait 10m, reviewer
- **THEN** it shows step 2 as `wait` with `for` 10m, and nothing is recorded

#### Scenario: Rehearsing a flow with every cue
- **WHEN** a person rehearses a flow of an actor step with id `build`, a `wait` with id `pause` whose `for` is the
  flow's input `delay`, a `wait-until`, an `ask`, a `wait-for` and a `wait` whose `for` is
  `{step: pause, output: for}`, giving `--input delay=5m`
- **THEN** it shows six steps: the actor's as before, the first wait's id and `for` 5m, the wait-until's `until` and
  zone, the ask's headline, its answer's type, its role and its time limit, the wait-for's source, endpoint,
  repository and time limit, and the last wait's `for` as `from step pause's for`

#### Scenario: Rehearsing an ask with a choice and a recommendation
- **WHEN** a person rehearses a flow whose ask's answer is a choice of `ship` and `hold`, recommending `ship`
- **THEN** its line shows `answer choice: ship, hold` and `recommendation ship (<rationale>)`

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

### Requirement: An input of several types takes a value of any of them
A tool input declared as a list of types SHALL take a value written in the form of any one of them, parsed and
checked as that type and recorded as that type's value. A value in none of the forms SHALL be refused, naming the
field and every form the list takes.

#### Scenario: A time of day for until
- **WHEN** a person sets a flow whose step is `{tool: wait-until, with: {until: "09:00"}}`
- **THEN** config holds it, and the step's `until` is a time

#### Scenario: A timestamp for until
- **WHEN** a person sets a flow whose step is `{tool: wait-until, with: {until: "2026-12-12T09:00+11:00"}}`
- **THEN** config holds it, and the step's `until` is a datetime

#### Scenario: Neither form
- **WHEN** a person sets a flow whose step is `{tool: wait-until, with: {until: "9am"}}`
- **THEN** it is refused, naming the step and `with.until`, and both forms: a time of day such as `09:00` and a
  datetime such as `2026-12-12T09:00`, without `9am`

### Requirement: wait-until waits until a time of day or a timestamp
`wait-until` SHALL take `until`, required, a time of day (`09:00`, `09:00:30`) or a datetime
(`2026-12-12T09:00`, with an optional offset), and `zone`, optional, an IANA zone name. It SHALL pause until the
instant `until` names, worked out when its run starts.

#### Scenario: Waiting until a timestamp
- **WHEN** a flow's step is `{tool: wait-until, with: {until: "2026-12-12T09:00+11:00"}}`, and it starts on
  5 December
- **THEN** its run pauses until `2026-12-12T09:00:00+11:00`

### Requirement: A time of day is read in the step's zone, or the recording machine's
A time of day SHALL be read in `zone` when the step names one, else in the zone of the machine that records the
pause. The pause SHALL record the instant it works out, so it holds on whichever machine resumes it.

#### Scenario: A time of day in the machine's zone
- **WHEN** a flow's step is `wait-until` `09:00`, and it starts at 08:00 on 6 December on a machine in Sydney
- **THEN** its run pauses until `2026-12-06T09:00:00+11:00`

#### Scenario: A time of day in a named zone
- **WHEN** a flow's step is `wait-until` `09:00` with `zone: Europe/London`, and it starts at 08:00 on 6 December
  on a machine in Sydney
- **THEN** its run pauses until 09:00 in London on 6 December, `2026-12-06T09:00:00+00:00`

### Requirement: A machine whose zone can't be named is refused when a step needs it
The machine's zone SHALL be `TZ` when it's set, which SHALL then be an IANA zone name, else the zone the OS names.
When a `wait-until` step without `zone` needs the machine's zone and neither names an IANA zone, performing or
resuming SHALL be refused with `environment.zone-unknown`, recording nothing, its fix naming the step's `zone` and
`TZ`. A step that doesn't need it SHALL NOT be refused.

#### Scenario: TZ that isn't a zone name
- **WHEN** a person performs a flow whose step is `wait-until` `09:00` with `TZ=AEST-10AEDT`
- **THEN** it is refused with `environment.zone-unknown`, naming `TZ` and the step's `zone` as fixes, and nothing is
  recorded

#### Scenario: A step that names its zone
- **WHEN** a person performs a flow whose step is `wait-until` `09:00` with `zone: Europe/London`, with
  `TZ=AEST-10AEDT`
- **THEN** it pauses until 09:00 in London

#### Scenario: TZ names the zone
- **WHEN** a person performs a flow whose step is `wait-until` `2099-01-01T09:00` with `TZ=Europe/London`
- **THEN** it pauses until `2099-01-01T09:00:00+00:00`

### Requirement: A time of day already passed today means the next one
A time of day SHALL mean its next occurrence in its zone: today's when it's still to come, else tomorrow's. At exactly
the time, it's due, and the step SHALL carry on without pausing.

#### Scenario: Passed today
- **WHEN** a flow's step is `wait-until` `09:00`, and it starts at 10:00 on 6 December in Sydney
- **THEN** its run pauses until `2026-12-07T09:00:00+11:00`

#### Scenario: At the time exactly
- **WHEN** a flow's step is `wait-until` `09:00`, and it starts at 09:00:00 in Sydney
- **THEN** the step ends without a pause, and the next step starts

### Requirement: A time of day in a clock change is resolved as RFC 5545 does
When the day a time of day falls on is one its zone skips that time (a clock going forward), it SHALL be due after
the gap, moved forward by its length. When the zone repeats it (a clock going back), it SHALL be due at the first
occurrence.

#### Scenario: A time the clocks skip
- **WHEN** a flow's step is `wait-until` `02:30`, and it starts at 01:00 on 4 October 2026 in Sydney
- **THEN** its run pauses until `2026-10-04T03:30:00+11:00`

#### Scenario: A time that happens twice
- **WHEN** a flow's step is `wait-until` `02:30`, and it starts at 01:00 on 5 April 2026 in Sydney
- **THEN** its run pauses until `2026-04-05T02:30:00+11:00`, the first occurrence

### Requirement: A timestamp without an offset is read in the step's zone
A datetime without an offset SHALL be read in `zone` when the step names one, else in the zone of the machine that
starts the step, resolved as `value-types` resolves a local datetime in a clock change.

#### Scenario: A local timestamp in a named zone
- **WHEN** a flow's step is `wait-until` `2026-12-12T09:00` with `zone: Europe/London`, and it starts in Sydney
- **THEN** its run pauses until `2026-12-12T09:00:00+00:00`

### Requirement: A timestamp already past carries on straight away
A datetime at or before the instant the step starts SHALL be due at once: the step SHALL end without a pause, and the
next step's brief SHALL say it was already due when the step started.

#### Scenario: A past timestamp
- **WHEN** a flow's step is `wait-until` `2026-12-01T09:00Z`, and it starts on 5 December
- **THEN** the step ends without a pause, the next step starts, and its brief says the wait-until was already due at
  `2026-12-01T09:00:00+00:00` when it started

### Requirement: A zone beside an offset is refused
`zone` SHALL be refused when `until` is a datetime with an offset, since the offset already fixes the instant,
naming the step, `with.zone` and `with.until`, when the flow is set or swept. An unknown zone SHALL be refused as
`value-types` refuses one.

#### Scenario: A zone and an offset
- **WHEN** a person sets a flow whose step is `wait-until` `2026-12-12T09:00+11:00` with `zone: Europe/London`
- **THEN** it is refused, naming the step, `with.zone` and that `with.until` already has an offset

#### Scenario: An unknown zone
- **WHEN** a person sets a flow whose step is `wait-until` `09:00` with `zone: Mars/Olympus`
- **THEN** it is refused, naming the step, `with.zone` and that it must be an IANA zone name

### Requirement: wait-until's output says what it waited for and when it carried on
`wait-until`'s output SHALL be `until` (as it was given, typed: a time of day with the zone it was read in, or a
datetime), `due` (the instant it was due), `resumed` (when it carried on) and `early`: `yes` when someone cut it short,
`no` otherwise.

#### Scenario: A wait-until carried on when due
- **WHEN** a wait-until `09:00` read in Sydney is due at `2026-12-07T09:00:00+11:00`, and is resumed at 09:05
- **THEN** its output's `until` is 09:00 in `Australia/Sydney`, `due` `2026-12-07T09:00:00+11:00`, `resumed`
  `2026-12-07T09:05:00+11:00` and `early` `no`

#### Scenario: A wait-until cut short
- **WHEN** a wait-until due at 09:00 is resumed with `--now` at 08:30
- **THEN** its output's `due` is 09:00, `resumed` 08:30 and `early` `yes`

### Requirement: A shaped field names a schema troupe carries
A shaped field SHALL name the `$id` of a schema troupe carries, which its JSON must validate against. A recorded value
of a shaped field SHALL name its schema beside its data, so it can be read without the declaration. A declaration
whose shaped field names a schema troupe doesn't carry SHALL be refused whole.

#### Scenario: A shape troupe doesn't carry
- **WHEN** a declaration's input is shaped by `https://example.com/thing.schema.json`
- **THEN** troupe refuses the declaration, naming the field and the unknown schema

### Requirement: ask is declared in the contract's shape
`ask` SHALL be declared as data in the contract's shape. Its inputs SHALL be `headline`, `synopsis`, `detail`,
`answer`, `recommendation` and `to`, each shaped by the question schema, of which `headline` and `answer` are
required. Its outputs SHALL be `answer` (shaped as a typed value, whose type is the question's), and `reason`, `by`
and `role` (each text). It SHALL pause.

#### Scenario: ask's declaration
- **WHEN** troupe reads the declaration of `ask`
- **THEN** it has the required inputs `headline` and `answer`, the outputs `answer`, `reason`, `by` and `role`, and it
  pauses

### Requirement: A mid-step wait is due from when it's called
A mid-step `wait` SHALL be due at the instant the call was recorded plus `for`, and a mid-step `wait-until` at
`until`. When one is already due as its pause is recorded, troupe SHALL carry the run on at once, in the same
command, recording the resume as on time, and the call's result SHALL say it was already due.

#### Scenario: A mid-step wait
- **WHEN** an agent calls `wait` with `{"for": "15m"}` at 14:32 in Sydney
- **THEN** its run's pause is due at `2026-12-07T14:47:00+11:00`

#### Scenario: A wait-until already past
- **WHEN** an agent calls `wait-until` with `{"until": "2026-12-01T09:00:00Z"}` on 7 December
- **THEN** the pause and its resume are recorded together, the run carries on in the same `perform`, which doesn't
  exit 4, and the call's result says it was already due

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

### Requirement: ask's mid-step inputs are its question, with a recommendation required
`ask`'s `midStep` inputs SHALL be `headline`, `synopsis`, `detail`, `answer`, `recommendation` and `to`, each shaped
as its step input is, of which `headline`, `answer` and `recommendation` are required. They SHALL NOT include a time
limit. Its call's result SHALL be its outputs: `answer`, `reason`, `by` and `role`.

#### Scenario: ask's mid-step declaration
- **WHEN** troupe reads `ask`'s `midStep`
- **THEN** it has the required inputs `headline`, `answer` and `recommendation`, the optional `synopsis`, `detail` and
  `to`, and no `timeout` or `onTimeout`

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

### Requirement: A rehearsal records, asks and calls nothing
A rehearsal of a perform SHALL record no event, open no question, and ask no source or credential tool, whatever
cues its steps use.

#### Scenario: Rehearsing every cue changes nothing
- **WHEN** a person rehearses a flow that uses `wait`, `wait-until`, `ask` and `wait-for`
- **THEN** the theatre's events are unchanged, `troupe status` lists no open question, and the source sees no request

### Requirement: A rehearsal refuses what perform refuses, with the same code
A refusal a rehearsal catches before any step would start (a bad reference, a malformed tool input, an unknown
source, a missing input or one its type or bounds refuse) SHALL carry the code `troupe perform` refuses it with.

#### Scenario: The same refusal from perform and its rehearsal
- **WHEN** a flow's tool step names an output its earlier step doesn't declare, or has an input its tool refuses, or
  a wait-for names a source troupe doesn't know, and a person runs `troupe perform` and `troupe perform --rehearse`
- **THEN** both are refused with the same code, and nothing is recorded

### Requirement: An actor's rehearsal shows only its run
A rehearsal of an actor, or of a flow of actor steps only, SHALL show only what an actor's run would start with:
none of a tool step's fields.

#### Scenario: An actor-only flow
- **WHEN** a person rehearses a flow of two actor steps
- **THEN** each step shows its actor, runner, stage, effects, effect check, config, character, direction,
  workspace, runtime and passthrough, with no approvers, and no step id, role, time limit or source

### Requirement: A tool step's inputs read as given wherever they're shown
Wherever troupe shows a tool step's inputs or outputs as text (a run's status, a step's brief, the Steps tool and a
rehearsal), each SHALL read the same way, by what it is: a typed value as its value, an answer declaration as its
type, with a choice's option labels, a recommendation as its answer and rationale, a question's detail as its count,
text as itself, and any other shaped data as compact JSON. None SHALL read as `None`.

#### Scenario: An ask's inputs in status
- **WHEN** an ask step's `answer` is a choice of `ship` and `hold` and its `recommendation` is `ship` because "it's
  one line", and a person runs `troupe status` on its run
- **THEN** its tool line shows `answer choice: ship, hold` and `recommendation ship (it's one line)`, and no `None`

#### Scenario: An ask of each answer type
- **WHEN** an ask step's answer is each of the nine types in turn, with a recommendation the type takes
- **THEN** status, the next step's brief and Steps each show the answer's type and the recommendation as given, and
  none shows `None`

#### Scenario: Several labels recommended
- **WHEN** an ask's answer is a choice with `several` and its recommendation is the labels `a` and `b`
- **THEN** it reads `recommendation a, b (<rationale>)`

#### Scenario: Other text recommended
- **WHEN** an ask's answer is a choice that allows other and its recommendation is other text `later`
- **THEN** it reads `recommendation other: "later" (<rationale>)`

### Requirement: An ask's brief says what it asked for
An answered ask's brief SHALL say, before its answer, the type of answer it asked for and, when it had one, the
answer it recommended and why, as the step's inputs read.

#### Scenario: The step after an ask with a recommendation
- **WHEN** step 1 asked for a choice of `ship` and `hold`, recommending `ship` because "it's one line", was answered
  `ship`, and step 2 starts
- **THEN** step 2's direction tells it `It asked for choice: ship, hold, recommending ship (it's one line).`, then
  who answered what

#### Scenario: An ask without a recommendation
- **WHEN** step 1 asked for a yes-no, with no recommendation, and was answered
- **THEN** its brief says `It asked for yes-no.`
