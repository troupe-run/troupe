# Design: value-types

## Context

See proposal.md, "Why". The owner's rules (#126's three decision comments on scoping question 7 and the date
bounds, and #640's scoping question 5 for the duration form) settle what each type accepts. This design settles the
shapes: the schema's, the SDK's API, and a handful of edge cases the rules don't name, each recorded below as a
decision so the owner can see it.

Constraints that shape it:

- The SDK (`troupe-plugin-sdk`) imports nothing of troupe's and depends only on the standard library
  (spec: plugin-sdk). Its API is plain functions and immutable values.
- The protocol's schemas are the source of truth (decision #7) and are strict (spec: protocol). Every schema under
  `protocol/schemas/` is already checked for strictness and draft 2020-12 by core's tests, so a new file is covered
  without new wiring.
- A malformed or ambiguous input is an error naming the input and the fix, never a fall-through
  (openspec/config.yaml).

## Goals / Non-Goals

**Goals:**

- One schema and one implementation for the eight types, ready for the slices that use them (#647–#654).
- A refusal shape that every later surface (flow set, `troupe perform --input`, `troupe answer`, an agent's tool
  call) can turn into its own error, without re-deciding what went wrong.

**Non-Goals:**

- Error codes in `protocol/schemas/error/`. Each later slice adds the code its surface raises (a flow's
  `config.*`, an answer's `question.*`), with the test that raises it, as `protocol_guard` requires. This slice
  raises nothing through core.
- Finding the recording machine's IANA zone. The SDK takes it as an argument (D4). The first slice that records a
  zone-bearing value from core (#648 or #651) supplies it through core's platform seam.
- Reusable, named answer types (a follow-up Feature).

## Decisions

### D1: One schema file, `protocol/schemas/value.schema.json`, definitions only

It has `$defs/declaration` (a `oneOf` over eight branches, one per type, told apart by `type`'s `const`) and
`$defs/value` (likewise), plus the shared pieces: `duration`, `date`, `time`, `datetime`, the today-relative bound,
`zone`, `label` and `consequence`. It's shaped like `runtime.schema.json`: definitions that other schemas refer to
(the flow schema's inputs, the question's answer type) when their slices land.

*Alternatives:* one file per type (eight files for small definitions, and the union still needs a home); the
definitions inside `config/flow.schema.json` (questions and tools use them too, and they're not config).

### D2: A recorded value is tagged with its type: `{"type": ..., "value": ...}`

| Type | Recorded |
|---|---|
| `text` | `{"type": "text", "value": "Keep the v1 flag"}` |
| `number` | `{"type": "number", "value": 12.5}` |
| `duration` | `{"type": "duration", "value": 5400}` (whole seconds) |
| `date` | `{"type": "date", "value": "2026-12-24"}` |
| `time` | `{"type": "time", "value": "12:00:00", "zone": "Australia/Sydney"}` |
| `datetime` | `{"type": "datetime", "value": "2026-12-24T09:00:00+11:00"}` |
| `yes-no` | `{"type": "yes-no", "value": "yes"}` |
| `choice` | `{"type": "choice", "value": ["Keep"]}`, or `{"type": "choice", "other": "Keep both"}` |

Tagging makes a recorded value self-describing, which #649's principle needs: any step reads back earlier steps'
values "by name and type". Each form is canonical, so equal values are recorded identically, except a datetime, which
keeps the offset it was recorded with (as #640's `2026-12-06T09:00+11:00` example does) and compares as an instant.
A choice is always a list, of length one without `several`, so a reader handles one shape. `other` replaces `value`
rather than sitting in the list, so free text can never be mistaken for a label.

*Alternative:* bare values (`5400`). Rejected: a bare `"2026-12-24"` could be text or a date, and a reader would need
the declaration to read the record.

### D3: The SDK's API, `troupe_plugin_sdk.values`

- `read_declaration(data, *, field) -> Declaration`: from the JSON (or YAML-loaded) mapping. `Declaration` is a union
  of eight frozen dataclasses (`Text`, `Number`, `Duration`, `Date`, `Time`, `DateTime`, `YesNo`, `Choice`, with
  `Option`). Each has `to_data()`.
- `parse(declaration, given, *, field, recording) -> Value`: a value as given. `given` is a `str` for every type (the
  CLI's and YAML's form), a JSON number for `number`, a list of labels for a choice with `several`, or `Other(text)`
  for a choice's free text. Parse then checks, so every parsed value fits.
- `check(declaration, value, *, field, recording) -> None`: a value already typed (a recommendation, a recorded
  output) against a declaration.
- `read_value(data, *, field) -> Value` and `Value.to_data()`: the recorded form (D2). `Value` is a union of eight
  frozen dataclasses holding Python values (`Decimal`, `int` seconds, `date`, `time` plus zone name, aware
  `datetime` at a fixed offset, `"yes"` or `"no"`, a tuple of labels or other text).

`field` is the caller's name for the place (`inputs.pr`, `answer`). The SDK appends the part inside a declaration
(`inputs.when.max`, `options[1].label`).

The given form for a JSON caller (an agent's tool call) is decided by its slice. It maps onto these inputs.

### D4: The clock and the zone are passed in, as `Recording(now, zone)`

`now` is an aware `datetime`, and `zone` a `zoneinfo.ZoneInfo`: the recording machine's. Today-relative bounds,
datetimes without an offset and times without a declared zone use them. The SDK never reads the clock or the
machine's zone itself, so its functions are pure and testable at any instant, and a hosted deployment can pass a
person's zone rather than the server's.

### D5: Refusals are two exceptions with one shape

`ValueRefused` and `DeclarationRefused`, both subclasses of `Refused(ValueError)`, carry `field`, `value` (as given,
or the `MISSING` sentinel when the field wasn't there, since `None` could be a value given), `problem` and `valid`.
The message reads `"<field>: <value> <problem>; valid: <valid>"`, leaving the value out when it's `MISSING`, for
example `answer: '12 files' isn't a bare number; valid: a number such as 12, -3 or 12.5, with no unit, + sign,
exponent or separator (the unit, files, is only a label)`.
A caller that needs a code maps the kind: a declaration refused when a flow is set is a config error, a value refused
when answering is the answer's error. They're not `ProtocolError`s, because a refused answer from a person isn't a
broken contract.

### D6: A number is a `Decimal`, never rounded, and recorded as a JSON number

Parsing goes through `Decimal`, so precision is counted on the digits as written (`2.50` has two places) and `0.1`
is exact. A JSON number given by a caller is read through its shortest repr. The recorded value is an integer when
`precision` is 0 or the number is whole, otherwise a JSON number. Too many places are refused, not rounded, since
rounding would record a value nobody gave. For the same reason a number a JSON number can't hold exactly (a whole
number past 2^53 − 1, or a decimal its shortest repr doesn't give back) is refused wherever it appears, and a
duration's or today-bound's parts are capped at 9 digits, so every duration's seconds stay exact too.

### D7: Text must not be blank (a choice made here)

The rules don't say whether empty text is a value. An empty or all-whitespace answer is almost always a slip, and
refusing it loses nothing (the person types something), while accepting it records an answer nobody gave. Text is
otherwise recorded as given, with no trimming.

### D8: A today-relative bound on a datetime compares dates (a choice made here)

`min: today` on a datetime could mean "now" or "the start of today", and `max: today+7d` "this time next week" or
"the end of that day". The owner's date rule (`min: today` is "not before today") reads as calendar days, so for a
datetime the value's date in the recording zone is compared with the bound's date: `max: today+7d` includes all of
that day. A literal datetime bound compares as an instant.

### D9: Zones need a zone database, which Windows lacks; tzdata is a dev dependency

`zoneinfo` reads the system's database on Linux and macOS. Windows has none, and Python then needs the `tzdata`
package. The SDK can't depend on it (spec: plugin-sdk), so:

- `tzdata` joins the workspace's dev group, so the SDK's tests run on Windows CI. The lockfile change is that one
  package.
- An unknown zone name is refused as unknown only when the database is present. When `zoneinfo` finds no database at
  all, the refusal says so and names the fix (install `tzdata`), so a Windows plugin isn't told `Europe/London`
  doesn't exist.
- The first slice that records zones in core adds `tzdata` to `troupe`'s own dependencies.

A zone name must also match the IANA form (letters, digits, `_`, `-`, `+` and `/`, no leading `/` and no `..`), so
a path can never reach `zoneinfo`. A name must also be one the database lists, exactly: on a case-insensitive filesystem (macOS, Windows) `zoneinfo` loads `europe/london`, which Linux refuses, so the SDK checks the name against `available_timezones()` and refuses the wrong case everywhere.

### D10: A local datetime in a clock change is resolved as RFC 5545 does (owner, 2026-12-05)

Without an offset, `2026-10-04T02:30` doesn't exist in Sydney (clocks jump 02:00 → 03:00), and `2026-04-05T02:30`
happens twice. As proposed, both were refused, asking for an offset. The owner changed it, so nobody has to type a
zone: as in RFC 5545 (iCalendar), a skipped time moves forward by the gap (`03:30+11:00`), and a repeated time is its
first occurrence (`02:30+11:00`). The resolved offset is recorded, so whatever reports the value shows it. Both
come from reading the local time with `fold=0` and converting it through UTC back into the zone. A historical offset
that isn't whole minutes (local mean time before 1900) can't be written in the recorded form, so it's refused,
asking for an offset.

*Rejected:* refusing (as proposed), and Python's bare `fold=0`, which keeps a skipped time's wall clock at an offset
the zone never had then.

### D11: A time window can't wrap past midnight (a choice made here)

`min: 22:00, max: 06:00` could mean overnight, or be a mistake. Bounds are compared as plain local times, so it's
refused as `min` above `max`. The owner confirmed it (2026-12-05): an overnight window is written as a `datetime` window (`min: 2026-12-05T22:00`, `max: 2026-12-06T06:00`), and the refusal's fix and the SDK's README say so.

### D12: Choice labels are matched exactly and must differ ignoring case

Matching is exact, as `yes-no` has no aliases: a value that isn't a label is refused, listing every label. Labels
that differ only in case (`Keep`, `keep`) are refused in the declaration, since a person reading the brief couldn't
tell which they're choosing. A label has no surrounding whitespace, so what's displayed is what's typed. Several
labels are recorded in the declaration's order, so the same set is always recorded the same way.

### D13: A yes-no's consequences are `consequences: {yes, no}`

Each optional, and at least one when `consequences` is present (an empty object says nothing). *Alternative:*
`yes: {consequence}` and `no: {consequence}`, parallel to options, rejected as two levels for one field.

### D14: A new spec, `value-types`, rather than requirements in `plugin-sdk`

The later slices refer to these rules from flows, tools and questions, so they belong to a capability of their own.
`plugin-sdk`'s existing requirements already cover where the code lives and what it may depend on.

## Risks / Trade-offs

- [A JSON number loses precision past about 15 significant digits] → Values are checked as `Decimal` when given; the
  recorded form is a JSON number for readers in any language. Numbers in flows and answers are small. If a type ever
  needs exact large decimals, the recorded form can gain a string variant.
- [Later slices find the given form doesn't fit their surface] → `parse` takes plain Python values and `Other`. A
  surface maps its own syntax onto them without changing the rules.
- [The recording machine's IANA zone isn't known in core yet] → D4 keeps the SDK independent of it, and the first
  slice that needs it owns it.

## Migration Plan

Nothing to migrate: nothing records a typed value yet. The protocol's next release is a minor bump. The
infrastructure pull request adding `value-types`' Purpose to `oob/troupe-spec-purposes.json` merges after this one.
