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

### D1. An input may be one of several types: a list of declarations (owner, 2026-12-06: #648 question A)

A tool field's `value` is a type declaration, or a list of two or more. The schema's `field.value` becomes
`oneOf: [declaration, {type: array, minItems: 2, items: <declaration of number, duration, date, time, datetime or
yes-no>}]`. The SDK checks that the types are distinct, since a schema can't. `text`, `choice` and `zone` can't be in
a list, because their forms take strings another type's form also takes (any text, an option's label, an IANA-shaped
name such as `UTC`). The rest have forms that never overlap: a bare number, a number with a unit, `YYYY-MM-DD`,
`HH:MM`, a date with `T`, and `yes` or `no`. So at most one type can take a given value, and order doesn't matter.

A new SDK module, `troupe_plugin_sdk.value_lists`, has `read_one_of` and `parse_one_of(declarations, given, *,
field, recording)`; `values` would otherwise pass the size gate's limit, and its forms move to `value_forms`, which
both share. A value whose form fits
one type is parsed and checked as that type, and that type's refusal stands: `2026-02-30T09:00` is refused as a
datetime that doesn't exist. A value in no type's form is refused with `ValueRefused(field, given, "isn't in
any of the forms it takes", "<form 1>, or <form 2>")`. Each type's form is the SDK's own wording, already used in its refusals.
`tools.Field.value` becomes a tuple of declarations, of length 1 for a single type, so every caller handles one
shape.

- *Alternative (question A, option 2):* two inputs, `at` (time) and `until` (datetime), with exactly one given. No
  contract change, but it isn't Q5's `until: "09:00"`.
- *Alternative (option 3):* `until` as `text`, parsed by the tool. Rejected: the declaration wouldn't say what it
  takes.
- *Alternative:* a union type inside `value-types`. Rejected: questions' answers and flow inputs don't need it yet,
  and the value types are a wider contract. A list at the tool-field level is the smallest change, and can move into
  `value-types` later if answers need it.

### D2. A `zone` value type (owner, 2026-12-06: #648 question B, revising #640 Q7's eight types)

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

- `recording(given, now, machine) -> values.Recording`: the recording its inputs are parsed in, at `now`.
  `wait_until` returns one in the step's `zone` when one is given and is a known zone, one in UTC when the `zone` is
  unknown (the field check refuses it), and otherwise one in `machine()`, the machine's zone, asked only then (D8).
  Every other tool's inputs are parsed in UTC.
- `problems(given) -> list[tools.Problem]`: rules across fields, each naming its fields and what's valid, checked
  after every field has parsed. `wait_until` refuses `zone` when `until` is a datetime written with an offset,
  using a new SDK helper, `values.has_offset(text)`, which shares the datetime pattern.

`core/tools/running.py` dispatches both by name, as it does `start` and `resume`, with defaults for a tool that has
none. `tools.inputs` (at run time) and config's `flow_problems` (at set and sweep) both call `recording` first, so a
step's values are read the same way in both places.

- *Alternative:* a generic rule that an input named `zone` sets the zone of the others. Rejected: it's a hidden
  convention, and a plugin couldn't tell from the declaration.

### D4. Working out the instant (`core/tools/wait_until.py`)

`start(inputs, now)` needs nothing but the typed inputs and the clock. A time of day carries its zone, and a datetime
is already an instant (D3 parsed it in the step's zone). `now` is to the second, as `wait` has it.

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

`until` (the typed value as given: a time of day with the zone it was read in, or a datetime with its offset), `due`,
`resumed` and `early`, all required, as `wait`'s are. There's no `zone` output. The zone a time of day was read in is
already in `until`, the step's `zone` is in the run's recorded inputs, and a datetime's offset fixes its instant. For
a local datetime, the zone it was placed in can't be told from the parsed value alone, and recording a guess would be
worse than recording nothing.

### D6. The brief says "already due"

`briefs.ToolBrief.said` stays tool-agnostic. When a tool run has no pause and its `due` is before its `resumed`, it
reads `Already due <due> when it started; carried on <resumed>.` Otherwise it's unchanged (`Due …, carried on …`,
with `, cut short by …`). `wait 0s` and a time reached exactly have `due` equal to `resumed`, so they read as before.

### D7. The registry and the docs

`core/tools/wait-until.json` makes `wait-until` available (#647 D2: "it adds its JSON file"). `running.py` gains its
branch. The flow schema's `tool` description and the generated `models.py` say which tools this troupe has.
`build-a-flow.md` gains a "Wait until a time" section. `cli.md`'s resume and status entries show a wait-until line.
`events.md` shows a wait-until pause and its output.

### D8. The machine's zone is a platform seam, asked only when a step needs it (owner, 2026-12-06: #648 question C)

#647 read tool inputs with a UTC recording (`plan.py`'s `_utc()`), which a duration doesn't depend on, and troupe had
no way to name the machine's zone. `troupe.platform.zones.machine_zone(env)` now names it as an IANA zone:

- `TZ`, when set, must be an IANA name the database knows (POSIX's leading `:` allowed). A `TZ` that's set but isn't
  one (`AEST-10AEDT`, `europe/london`) is refused, never passed over for the OS's zone: a malformed input is an error,
  not a fall-through.
- Otherwise the OS, through `tzlocal` (a new dependency): /etc/localtime or systemd on Linux and macOS, the registry
  with CLDR's Windows-to-IANA table on Windows. A failure to read it, or a name the database doesn't know, names none.
- When neither names one, `troupe.core.zones` refuses with `environment.zone-unknown` (details: `reason`, and `tz`
  when TZ was set), whose fix is to give the step a `zone` or set `TZ`. troupe never guesses a zone.

The session carries a zone provider (`Session.zone`, given the session's env; `machine_zone` by default), so tests
pin it as they pin the clock. #649 reads its `--input` values through the same function. `plan_steps(merged, name,
now, zone)` takes the session's clock and a lazy `zone`. `running.recording` asks it only
for a `wait-until` step without its own `zone`, so a `wait`, or a step naming its zone, never needs the machine's.
Config's check reads values in UTC, since only their form is checked there. The zone changes what a step records:
two machines that share a repository and differ in zone read `09:00` differently, and each records the instant it
worked out, so the pause holds wherever it's resumed. `contributing/platform.md` and build-a-flow say so.

## Risks / Trade-offs

- [Tests depend on the machine's zone] → every test passes a `Recording` with an explicit zone (Australia/Sydney,
  Europe/London) and a fixed clock. The DST cases use 2026's real Sydney transitions, which `tzdata` (already a
  dependency) supplies on every platform.
- [The time of day's zone at set versus at run] → config parses `until` at set time only to check it. The run parses
  it again with the run's recording. A machine in another zone that runs the step reads it in its own zone, as Q5
  rule 2 says ("the zone of the machine that records the pause").

## Migration Plan

None. It's pre-1.0, a single-type declaration still validates, and no recorded field changes meaning.
