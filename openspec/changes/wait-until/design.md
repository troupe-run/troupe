# Design: wait-until

## Context

See proposal.md for why. #647 (`pause-and-resume`) built tool steps: a registry of declarations read from JSON beside
`core/tools/__init__.py`; config's tool-step check (`flow_problems`), which parses each `with` value against its
declared type with `values.parse`; `core/tools/running.py`, which dispatches a step's `start` and `resume` to the
tool's module; a `TimeCue` holding an aware instant; `Run.Paused` / `Run.Resumed`; `troupe resume`; and status, logs
and briefs. Status, logs, resume, `--now` and discard all work from the cue and the tool's name, so they hold for
`wait-until` unchanged.

Two things `wait` didn't need are new:

- `until` takes two forms, a time of day or a timestamp, in one field (#640 Q5's own examples). A tool field declares
  exactly one type today.
- `zone` names a zone, and there's no value type for one. It also changes how `until` is read, which no single
  field's declaration can say.

## Goals / Non-Goals

**Goals:**

- `wait-until` as #640 Q5 decided, with every rule a test can falsify. Times are worked out from a clock and zone
  passed in as data.
- The declaration says what each input takes, so a later UI or plugin reads it without knowing the tool.

**Non-Goals:**

- An agent calling `wait-until` mid-step (Q5 rule 5): the runner-resume slice.
- The house waking a performance when it's due (#63).

## Decisions

### D1. An input may be one of several types: a list of declarations *(owner: #648 question A)*

A tool field's `value` is a type declaration, or a list of two or more. The schema's `field.value` becomes
`oneOf: [declaration, {type: array, minItems: 2, items: <declaration of number, duration, date, time, datetime or
yes-no>}]`. The SDK checks that the types are distinct, since a schema can't. `text`, `choice` and `zone` can't be in
a list, because their forms take strings another type's form also takes (any text, an option's label, an IANA-shaped
name such as `UTC`). The rest have forms that never overlap: a bare number, a number with a unit, `YYYY-MM-DD`,
`HH:MM`, a date with `T`, and `yes` or `no`. So at most one type can take a given value, and order doesn't matter.

`troupe_plugin_sdk.values` gains `parse_one_of(declarations, given, *, field, recording)`. A value whose form fits
one type is parsed and checked as that type, and that type's refusal stands: `2026-02-30T09:00` is refused as a
datetime that doesn't exist. A value in no type's form is refused with `ValueRefused(field, given, "isn't any of
these", "<form 1>, or <form 2>")`. Each type's form is the SDK's own wording, already used in its refusals.
`tools.Field.value` becomes a tuple of declarations, of length 1 for a single type, so every caller handles one
shape.

- *Alternative (question A, option 2):* two inputs, `at` (time) and `until` (datetime), with exactly one given. No
  contract change, but it isn't Q5's `until: "09:00"`.
- *Alternative (option 3):* `until` as `text`, parsed by the tool. Rejected: the declaration wouldn't say what it
  takes.
- *Alternative:* a union type inside `value-types`. Rejected: questions' answers and flow inputs don't need it yet,
  and the value types are a wider contract. A list at the tool-field level is the smallest change, and can move into
  `value-types` later if answers need it.

### D2. A `zone` value type *(owner: #648 question B)*

`value.schema.json` gains `declarationZone` (`{type: "zone"}`, no other field) and `valueZone` (`{type: "zone",
value: <$defs/zone>}`). The SDK's `Zone` declaration and `ZoneValue(name)` parse through the existing `_load_zone`,
with `ValueRefused` as the refusal kind, so the wording matches the `time` declaration's zone, case-sensitivity
included. `TYPES` gains `zone`, between `datetime` and `yes-no`.

value-types' Purpose names "the eight types", so archiving edits it to "the value types". The Purpose record in
troupe-run/infrastructure's `oob/troupe-spec-purposes.json` is then updated in an infrastructure pull request that
merges after this one (config.yaml's rule).

- *Alternative (option 2):* `zone` as `text`, checked by wait-until's code. The declaration under-describes it.

### D3. A tool can carry rules across its inputs, in its own module

Two rules relate inputs: `zone` changes how `until` is read, and `zone` beside an offset is refused. Each tool module
may define:

- `recording(given, recording) -> values.Recording`: the recording its inputs are parsed in. `wait_until` returns
  the recording with the step's `zone` when one is given and is a known zone. Otherwise it returns the recording
  unchanged, and the field check refuses an unknown `zone`.
- `problems(given) -> list[tools.Problem]`: rules across fields, each naming its fields and what's valid, checked
  after every field has parsed. `wait_until` refuses `zone` when `until` is a datetime written with an offset,
  using a new SDK helper, `values.has_offset(text)`, which shares the datetime pattern.

`core/tools/running.py` dispatches both by name, as it does `start` and `resume`, with defaults for a tool that has
none. `tools.inputs` (at run time) and config's `flow_problems` (at set and sweep) both call `recording` first, so a
step's values are read the same way in both places.

- *Alternative:* a generic rule that an input named `zone` sets the zone of the others. Rejected: it's a hidden
  convention, and a plugin couldn't tell from the declaration.

### D4. Working out the instant (`core/tools/wait_until.py`)

`start(inputs, recording)` takes the step's recording. `now` is to the second, as `wait` has it, and `zone` is the
step's zone or the machine's.

- **A time of day:** `today` is `now`'s date in the zone. The candidate is that day's time placed in the zone, then
  tomorrow's if the candidate is before `now`. Placing follows RFC 5545 as the SDK's datetimes do: a skipped time
  moves forward by the gap, and a repeated one is its first occurrence. The SDK's private `_place` becomes a public
  `values.place(naive, zone)`, and both use it. A candidate equal to `now` is due: `Done`, with no pause.
- **A datetime:** already an instant (an offset given, or placed in the step's zone when parsed). If it's at or
  before `now`, it's `Done` with no pause, and `due` is the timestamp itself, earlier than `resumed`.
- Otherwise it's `Pause(TimeCue(due))`, with `due` written at the offset it has in the zone (or its own offset).

The instant can't overflow. A time of day is at most a day ahead, and a datetime is one the SDK already accepted.
`resume` gives the output as `wait` does: `early` only when it wasn't due yet.

The `TimeValue` that parsing records keeps its zone, which is the step's zone through D3, so `until` as recorded
says which zone it meant.

### D5. The output

`until` (the typed value as given: a time with its zone, or a datetime), `zone` (a `zone` value, only when `until`
was read in a zone: a time of day, or a datetime without an offset), `due`, `resumed` and `early`. `zone` is declared
`required: false`, the first optional output. The output check already allows one.

### D6. The brief says "already due"

`briefs.ToolBrief.said` stays tool-agnostic. When a tool run has no pause and its `due` is before its `resumed`, it
reads `Already due <due> when it started; carried on <resumed>.` Otherwise it's unchanged (`Due …, carried on …`,
with `, cut short by …`). `wait 0s` and a time reached exactly have `due` equal to `resumed`, so they read as before.

### D7. The registry and the docs

`core/tools/wait-until.json` makes `wait-until` available (#647 D2: "it adds its JSON file"). `running.py` gains its
branch. The flow schema's `tool` description and the generated `models.py` say which tools this troupe has.
`build-a-flow.md` gains a "Wait until a time" section. `cli.md`'s resume and status entries show a wait-until line.
`events.md` shows a wait-until pause and its output.

## Risks / Trade-offs

- [The owner picks question A's option 2 or B's option 2] → D1 and D2 are isolated. Option A2 swaps the list for two
  inputs, plus a `problems` rule for "exactly one". Option B2 swaps the type for a `problems` rule. D3 to D7 hold
  either way, and they're built first.
- [Tests depend on the machine's zone] → every test passes a `Recording` with an explicit zone (Australia/Sydney,
  Europe/London) and a fixed clock. The DST cases use 2026's real Sydney transitions, which `tzdata` (already a
  dependency) supplies on every platform.
- [The time of day's zone at set versus at run] → config parses `until` at set time only to check it. The run parses
  it again with the run's recording. A machine in another zone that runs the step reads it in its own zone, as Q5
  rule 2 says ("the zone of the machine that records the pause").

## Migration Plan

None. It's pre-1.0, a single-type declaration still validates, and no recorded field changes meaning.
