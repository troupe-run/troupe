## MODIFIED Requirements

### Requirement: The tool contract is a published schema
`protocol/schemas/tool/declaration.schema.json` SHALL define a tool's declaration: its name, a description, its
inputs and outputs (each a name, a description, whether it's required and its type: a type declaration from
`value-types`, or a list of two or more whose written forms don't overlap, meaning a value of any one of them), and
whether calling it pauses. It SHALL be strict, like every protocol schema.

#### Scenario: A declaration validates
- **WHEN** the declarations of `wait` and `wait-until` are checked against the schema
- **THEN** they validate

#### Scenario: A malformed declaration
- **WHEN** a declaration gives an input whose type is `boolean`
- **THEN** the schema refuses it

#### Scenario: A list of one type
- **WHEN** a declaration gives an input whose type is a list holding only `{"type": "time"}`
- **THEN** the schema refuses it, since one type is written as itself

### Requirement: The built-in tools are declared in the contract's shape
Each tool troupe has SHALL be declared as data in the contract's shape, the same shape a plugin's tool will use, and
troupe SHALL read a tool's inputs, outputs and whether it pauses only from its declaration.

#### Scenario: wait's declaration
- **WHEN** troupe reads the declaration of `wait`
- **THEN** it has one required input, `for`, a duration, and it pauses

#### Scenario: wait-until's declaration
- **WHEN** troupe reads the declaration of `wait-until`
- **THEN** it has a required input `until`, a time or a datetime, and an optional input `zone`, a zone, and it pauses

### Requirement: There are four tool names
A tool's name SHALL be one of `wait`, `wait-until`, `ask` and `wait-for`. Any other name SHALL be refused, naming
the four. Of the four, `wait` and `wait-until` SHALL be available: a step naming another SHALL be refused, saying it
isn't available yet and naming the tools that are.

#### Scenario: A tool that doesn't exist
- **WHEN** a person sets a flow whose step is `tool: run`
- **THEN** it is refused, saying there's no tool named `run` and that tools are wait, wait-until, ask and wait-for

#### Scenario: A tool not built yet
- **WHEN** a person sets a flow whose step is `tool: ask`
- **THEN** it is refused, saying `ask` isn't available yet and that `wait` and `wait-until` are

## ADDED Requirements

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
