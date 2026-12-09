# value-types Specification

## Purpose

Capability: `cap:protocol`, `cap:plugins`

The typed values that flow inputs, tool inputs and outputs, agent outputs and questions' answers use: the value types,
how a value of each is given, parsed, checked and recorded, and how a malformed declaration or value is refused. The
protocol's schema is the source of truth, and the plugin SDK holds the one implementation that core and plugins share.

## Requirements

### Requirement: There are nine value types
A type declaration SHALL name one of exactly nine types: `text`, `number`, `duration`, `date`, `time`, `datetime`,
`zone`, `yes-no` and `choice`. A declaration that names any other type, or none, SHALL be refused, naming the field
and the nine types. `zone` was added by the owner on 2026-12-06 (troupe#648), revising #640 Q7's eight.

#### Scenario: A declaration of each type
- **WHEN** the SDK reads `{"type": "duration"}`
- **THEN** it's a duration declaration, and the same holds for each of the nine types

#### Scenario: An unknown type
- **WHEN** the SDK reads `{"type": "boolean"}` for the field `inputs.ok`
- **THEN** it's refused, naming `inputs.ok.type`, `boolean` and the nine types

#### Scenario: No type
- **WHEN** the SDK reads `{"min": 1}`
- **THEN** it's refused, naming the field's `type` as required

### Requirement: The schema defines declarations and recorded values
`protocol/schemas/value.schema.json` SHALL define a type declaration and a typed value, as JSON Schema draft 2020-12,
strict like every other schema. Every declaration and value the SDK writes SHALL validate against it, and the SDK
SHALL refuse everything the schema refuses. The SDK also refuses what a schema can't express, such as a date that
doesn't exist or bounds the wrong way round.

#### Scenario: What the SDK writes validates
- **WHEN** the SDK writes a declaration or a typed value of any of the nine types
- **THEN** it validates against the schema's definition

#### Scenario: What only the SDK can refuse
- **WHEN** the SDK reads the recorded date `2026-02-30`
- **THEN** it's refused, though the schema's pattern accepts it

#### Scenario: A field the schema doesn't define
- **WHEN** the SDK reads `{"type": "text", "max": 5}`
- **THEN** it's refused, naming `max` as a field `text` doesn't take, and the schema refuses it too

### Requirement: A malformed declaration is refused, never a fall-through
A declaration SHALL be read whole or refused. An unknown field, a field of the wrong type, a bound that isn't a value
of the declared type, or `min` above `max` SHALL be refused, naming the field, the value and what's valid. No part of
a malformed declaration SHALL be ignored or replaced by a default.

#### Scenario: Bounds the wrong way round
- **WHEN** the SDK reads `{"type": "number", "min": 10, "max": 2}`
- **THEN** it's refused, naming `min`, `10`, `max` and `2`

#### Scenario: A bound of the wrong type
- **WHEN** the SDK reads `{"type": "duration", "max": "ten minutes"}`
- **THEN** it's refused, naming `max`, `ten minutes` and the duration form

### Requirement: Every refusal names the field, the value and what's valid
A refused value or declaration SHALL raise the SDK's refusal, carrying the field (the caller's name for it, with the
part of the declaration inside it), the value as given, the problem and what's valid, so each surface can word it and
give it its own error code. A declaration's refusal and a value's refusal SHALL be told apart.

#### Scenario: A refused answer's parts
- **WHEN** the SDK parses `12 files` for the field `answer` against `{"type": "number", "unit": "files"}`
- **THEN** the refusal names `answer`, `12 files`, that it isn't a bare number, and that a number such as `12` is valid

#### Scenario: A declaration's refusal and a value's are distinct
- **WHEN** a caller catches the SDK's refusals
- **THEN** a malformed declaration and a refused value raise different kinds, and both carry the same parts

### Requirement: A text value is any non-empty string
A `text` declaration SHALL take no other field. A text value SHALL be any string that has at least one character
other than whitespace, recorded as given. An empty or blank value SHALL be refused.

#### Scenario: Text is recorded as given
- **WHEN** the SDK parses `Keep the v1 flag` against `{"type": "text"}`
- **THEN** the value is that text, unchanged

#### Scenario: Blank text
- **WHEN** the SDK parses `   ` against `{"type": "text"}`
- **THEN** it's refused, naming the value as blank

### Requirement: A number is a bare decimal
A number value SHALL be written as decimal digits with an optional leading `-` and an optional fractional part
(`12`, `-3`, `12.5`), or given as a JSON number. A unit, a sign of `+`, an exponent, a thousands separator, or a
value that isn't finite SHALL be refused, naming the form.

#### Scenario: A decimal number
- **WHEN** the SDK parses `12.5` against `{"type": "number"}`
- **THEN** the value is the number 12.5

#### Scenario: A number with a unit attached
- **WHEN** the SDK parses `12 files` against `{"type": "number", "unit": "files"}`
- **THEN** it's refused, naming the value and the bare-number form

#### Scenario: A boolean is not a number
- **WHEN** the SDK parses the JSON value `true` against `{"type": "number"}`
- **THEN** it's refused, naming the value and the number form

### Requirement: A number's precision, bounds and unit
A `number` declaration SHALL take optional `precision` (decimal places, 0 meaning a whole number), `min`, `max` and
`unit`. A value with more decimal places than `precision`, or outside the bounds, SHALL be refused, naming them. A
value is never rounded. `unit` SHALL be only a label for display.

#### Scenario: Too many decimal places
- **WHEN** the SDK parses `2.5` against `{"type": "number", "precision": 0}`
- **THEN** it's refused, naming a whole number as valid

#### Scenario: Above the maximum
- **WHEN** the SDK parses `12` against `{"type": "number", "max": 10}`
- **THEN** it's refused, naming the range up to 10

#### Scenario: A bound finer than the precision
- **WHEN** the SDK reads `{"type": "number", "precision": 0, "min": 0.5}`
- **THEN** it's refused, naming `min` and that it must be a whole number

### Requirement: A number is one a JSON number holds exactly
A number, whether given, declared as a bound or recorded, SHALL be one a JSON number holds exactly: a whole number
from -9007199254740991 to 9007199254740991, or a decimal its shortest form gives back. Any other number SHALL be
refused, naming that it can't be recorded exactly, never rounded.

#### Scenario: A whole number past a double's integers
- **WHEN** the SDK parses `9007199254740992` against `{"type": "number"}`
- **THEN** it's refused, naming that it can't be recorded exactly and the range of whole numbers

#### Scenario: A decimal with too many digits
- **WHEN** the SDK parses `0.12345678901234567` against `{"type": "number"}`
- **THEN** it's refused, naming that it can't be recorded exactly

### Requirement: A duration is written in units that combine
A duration SHALL be written as one or more parts, each a whole number of up to 9 digits and a unit, from `d`, `h`, `m` and `s`, each
unit at most once and in that order (`90s`, `10m`, `1h30m`, `2d`). Anything else SHALL be refused, naming the form.
A duration SHALL be recorded in seconds, so equal lengths are equal values.

#### Scenario: A part with too many digits
- **WHEN** the SDK parses `1234567890s` against `{"type": "duration"}`, or reads it as a duration bound
- **THEN** it's refused, naming the duration form and its limit of 9 digits

#### Scenario: Two spellings of one length
- **WHEN** the SDK parses `90m` and `1h30m` against `{"type": "duration"}`
- **THEN** both values are 5400 seconds, and they are equal

#### Scenario: A duration in words
- **WHEN** the SDK parses `10 minutes` against `{"type": "duration"}`
- **THEN** it's refused, naming the value and the form, such as `10m` or `1h30m`

#### Scenario: Units out of order
- **WHEN** the SDK parses `30m1h` against `{"type": "duration"}`
- **THEN** it's refused, naming the form

### Requirement: A duration's bounds are durations
A `duration` declaration SHALL take optional `min` and `max`, each written as a duration. A value outside them SHALL
be refused, naming the bounds as written.

#### Scenario: A duration under the minimum
- **WHEN** the SDK parses `30s` against `{"type": "duration", "min": "1m"}`
- **THEN** it's refused, naming `1m` as the minimum

### Requirement: A date is a calendar date with no zone
A date value SHALL be written `YYYY-MM-DD` and SHALL be a real calendar date. It SHALL be recorded with no zone. Any
other form, or a date that doesn't exist, SHALL be refused, naming the form.

#### Scenario: A date
- **WHEN** the SDK parses `2026-12-24` against `{"type": "date"}`
- **THEN** the value is 24 December 2026, with no zone

#### Scenario: A date that doesn't exist
- **WHEN** the SDK parses `2026-02-30` against `{"type": "date"}`
- **THEN** it's refused, naming the value

#### Scenario: Another form
- **WHEN** the SDK parses `24/12/2026` against `{"type": "date"}`
- **THEN** it's refused, naming the form `YYYY-MM-DD`

### Requirement: Today-relative bounds are worked out when the value is given
A `date` or `datetime` bound MAY be `today`, `today+Nd` or `today-Nd`, with N of up to 9 digits. It SHALL be worked out from the recording
machine's clock and zone when the value is given or checked, never when the declaration is read. `time` SHALL NOT
take one.

#### Scenario: Not before today
- **WHEN** the SDK parses `2026-12-04` against `{"type": "date", "min": "today"}` on 5 December 2026
- **THEN** it's refused, naming `today` and the date it means, 2026-12-05

#### Scenario: Within a week
- **WHEN** the SDK parses `2026-12-12` against `{"type": "date", "max": "today+7d"}` on 5 December 2026
- **THEN** the value is accepted

#### Scenario: A today bound on a time
- **WHEN** the SDK reads `{"type": "time", "min": "today"}`
- **THEN** it's refused, naming `min` and the time form

### Requirement: A time is a time of day in a zone
A time value SHALL be written `HH:MM` or `HH:MM:SS`, on a 24-hour clock. It SHALL be recorded as the local time plus
a zone: the declaration's `zone` when it names one, or the recording machine's. A `zone` SHALL be an IANA zone name,
and an unknown one SHALL be refused.

#### Scenario: A time in the machine's zone
- **WHEN** the SDK parses `12:00` against `{"type": "time"}` on a machine in Australia/Sydney
- **THEN** the value is 12:00:00 in `Australia/Sydney`

#### Scenario: A time in the declaration's zone
- **WHEN** the SDK parses `09:00` against `{"type": "time", "zone": "Europe/London"}` on a machine in Sydney
- **THEN** the value is 09:00:00 in `Europe/London`

#### Scenario: An unknown zone
- **WHEN** the SDK reads `{"type": "time", "zone": "Mars/Olympus"}`
- **THEN** it's refused, naming `zone`, `Mars/Olympus` and that it must be an IANA zone name

#### Scenario: A zone name in the wrong case
- **WHEN** the SDK reads `{"type": "time", "zone": "europe/london"}`, on any platform
- **THEN** it's refused, naming the zone as unknown and saying names are case-sensitive

#### Scenario: Not a time of day
- **WHEN** the SDK parses `25:00` or `9am` against `{"type": "time"}`
- **THEN** it's refused, naming the form `HH:MM` or `HH:MM:SS`

### Requirement: A time's bounds are times in its zone
A `time` declaration SHALL take optional `min` and `max`, each a time of day, compared as local times in the value's
zone. `min` above `max` SHALL be refused, so a window can't run past midnight. The refusal SHALL say to write an
overnight window as a `datetime` window.

#### Scenario: Outside working hours
- **WHEN** the SDK parses `18:30` against `{"type": "time", "min": "09:00", "max": "17:00"}`
- **THEN** it's refused, naming 09:00 to 17:00

#### Scenario: A window past midnight
- **WHEN** the SDK reads `{"type": "time", "min": "22:00", "max": "06:00"}`
- **THEN** it's refused, naming `min` above `max`, and that an overnight window is written as a `datetime` window

### Requirement: A datetime is an instant
A datetime value SHALL be written `YYYY-MM-DDTHH:MM`, with optional `:SS`, and an optional offset (`Z` or `±HH:MM`).
Without an offset it SHALL take the recording machine's zone. It SHALL be recorded as an instant, with its offset,
so equal instants are equal values.

#### Scenario: A datetime with an offset
- **WHEN** the SDK parses `2026-12-24T09:00+11:00` against `{"type": "datetime"}`
- **THEN** the value is that instant, equal to `2026-12-23T22:00Z`

#### Scenario: A datetime without an offset
- **WHEN** the SDK parses `2026-12-24T09:00` on a machine in Australia/Sydney
- **THEN** the value is `2026-12-24T09:00:00+11:00`

### Requirement: A local datetime in a clock change is resolved as RFC 5545 does
A datetime without an offset that the recording machine's zone skips (a clock going forward) SHALL move forward by
the gap, and one the zone repeats (a clock going back) SHALL be its first occurrence, as RFC 5545 resolves them. The
resolved offset SHALL be recorded, so what's reported shows it.

#### Scenario: A time the clocks skipped
- **WHEN** the SDK parses `2026-10-04T02:30` on a machine in Australia/Sydney
- **THEN** the value is `2026-10-04T03:30:00+11:00`

#### Scenario: A time that happens twice
- **WHEN** the SDK parses `2026-04-05T02:30` on a machine in Australia/Sydney
- **THEN** the value is `2026-04-05T02:30:00+11:00`, the first occurrence

### Requirement: A datetime's bounds
A `datetime` declaration SHALL take optional `min` and `max`, each a datetime or a today-relative bound. A datetime
bound without an offset SHALL take the recording machine's zone. A today-relative bound SHALL compare the value's date
in that zone, so `max: today+7d` includes all of that day.

#### Scenario: Before the minimum instant
- **WHEN** the SDK parses `2026-12-24T08:00+11:00` against `{"type": "datetime", "min": "2026-12-24T09:00+11:00"}`
- **THEN** it's refused, naming the minimum

#### Scenario: Late on the last allowed day
- **WHEN** the SDK parses `2026-12-12T23:00` against `{"type": "datetime", "max": "today+7d"}` on 5 December 2026 in
  Sydney
- **THEN** the value is accepted

### Requirement: A yes-no value is yes or no only
A yes-no value SHALL be exactly `yes` or `no`. Any other value, including `y`, `true`, `1`, `Yes` and the JSON
booleans, SHALL be refused, naming the two values.

#### Scenario: A yes
- **WHEN** the SDK parses `yes` against `{"type": "yes-no"}`
- **THEN** the value is yes

#### Scenario: An alias
- **WHEN** the SDK parses `y` against `{"type": "yes-no"}`
- **THEN** it's refused as not yes or no

### Requirement: Each side of a yes-no can have a consequence
A `yes-no` declaration SHALL take an optional `consequences` with an optional `yes` and `no`, each a non-empty
description of what that answer does. It SHALL take no options and no `other`.

#### Scenario: Consequences on both sides
- **WHEN** the SDK reads `{"type": "yes-no", "consequences": {"yes": "merges the PR", "no": "closes it"}}`
- **THEN** the declaration has both consequences

#### Scenario: Free text on a yes-no
- **WHEN** the SDK reads `{"type": "yes-no", "other": "allowed"}`
- **THEN** it's refused, naming `other` as a field `yes-no` doesn't take

### Requirement: A choice has two or more labelled options
A `choice` declaration SHALL have `options`: two or more, each with a `label` and an optional `consequence`. Labels
SHALL be non-empty, with no control character or surrounding whitespace, and SHALL differ even ignoring case. Fewer
options or a repeated label SHALL be refused, naming them.

#### Scenario: One option
- **WHEN** the SDK reads a choice with the single option `Keep`
- **THEN** it's refused, naming `options` and that it needs two or more

#### Scenario: A repeated label
- **WHEN** the SDK reads a choice with the options `Keep` and `keep`
- **THEN** it's refused, naming both labels

### Requirement: A choice value is one of its options' labels
A choice value SHALL be given as an option's label, exactly as declared. A value that isn't a label SHALL be refused,
naming the value and every label. Without `several: true`, exactly one label SHALL be given.

#### Scenario: An option by its label
- **WHEN** the SDK parses `Keep` against a choice of `Keep` and `Discard`
- **THEN** the value is the option `Keep`

#### Scenario: Not an option
- **WHEN** the SDK parses `maybe` against a choice of `keep` and `drop`
- **THEN** it's refused as not an option, naming `keep` and `drop`

#### Scenario: Two labels for a single choice
- **WHEN** the SDK parses `Keep` and `Discard` together against a choice without `several`
- **THEN** it's refused, naming that only one option may be chosen

### Requirement: Several options can be chosen when the choice says so
A choice with `several: true` SHALL take one or more of its labels, each at most once, recorded in the order the
options are declared. None, or a repeated label, SHALL be refused.

#### Scenario: Two options
- **WHEN** the SDK parses `C` and `A` against a choice of `A`, `B` and `C` with `several: true`
- **THEN** the value is the options `A` and `C`, in that order

#### Scenario: No option
- **WHEN** the SDK parses no labels against a choice with `several: true`
- **THEN** it's refused, naming that at least one option is needed

### Requirement: Free text instead of an option needs other allowed
A choice with `other: allowed` SHALL take free text in place of any option, recorded as other text, not as a label.
Without it, free text SHALL be refused, naming the labels. `other` SHALL take only the value `allowed`.

#### Scenario: Something else
- **WHEN** the SDK parses the other text `Keep both` against a choice with `other: allowed`
- **THEN** the value is the other text `Keep both`

#### Scenario: Other text that isn't allowed
- **WHEN** the SDK parses the other text `Keep both` against a choice without `other`
- **THEN** it's refused, naming that only the options are accepted

### Requirement: A recorded value is checked against its declaration
The SDK SHALL check a typed value against a declaration: the value's type SHALL match, and it SHALL meet the
declaration's bounds, precision, options and zone, worked out at the time of the check. A value that doesn't fit
SHALL be refused as a parsed one would be.

#### Scenario: A recommendation that fits
- **WHEN** the SDK checks the duration value 5400 seconds against `{"type": "duration", "max": "2h"}`
- **THEN** the check passes

#### Scenario: A value of another type
- **WHEN** the SDK checks a date value against `{"type": "datetime"}`
- **THEN** it's refused, naming `date` and `datetime`

### Requirement: A recorded value reads back as it was written
A typed value SHALL be recorded with its type and its canonical form, and the SDK SHALL read a recorded value back
equal to the one it wrote. A recorded value the schema refuses SHALL be refused when read, naming where.

#### Scenario: Round trip
- **WHEN** the SDK writes any typed value and reads what it wrote
- **THEN** it gets an equal value

#### Scenario: A recorded duration that isn't whole seconds
- **WHEN** the SDK reads `{"type": "duration", "value": 1.5}`
- **THEN** it's refused, naming `value`

### Requirement: A zone is an IANA zone name
A `zone` declaration SHALL take no other field. A zone value SHALL be an IANA zone name the zone database knows,
matched with its case, and SHALL be recorded as that name. An unknown name SHALL be refused as a `time`
declaration's unknown zone is, naming the field and that it must be an IANA zone name.

#### Scenario: A zone
- **WHEN** the SDK parses `Europe/London` against `{"type": "zone"}`
- **THEN** the value is the zone `Europe/London`

#### Scenario: An unknown zone
- **WHEN** the SDK parses `Mars/Olympus` against `{"type": "zone"}`
- **THEN** it's refused, naming the field, `Mars/Olympus` and that it must be an IANA zone name

#### Scenario: A zone in the wrong case
- **WHEN** the SDK parses `europe/london` against `{"type": "zone"}`, on any platform
- **THEN** it's refused, naming the zone as unknown and saying names are case-sensitive

#### Scenario: A field a zone doesn't take
- **WHEN** the SDK reads `{"type": "zone", "min": "UTC"}`
- **THEN** it's refused, naming `min` as a field `zone` doesn't take

### Requirement: A datetime declaration can require an offset
A `datetime` declaration SHALL take an optional `offset`, whose only value is `required`. With it, a datetime given
without an offset SHALL be refused, naming the field and a form with an offset, and SHALL NOT take the recording
machine's zone. Any other value of `offset` SHALL be refused as a malformed declaration.

#### Scenario: A datetime with an offset where one is required
- **WHEN** the SDK parses `2026-12-08T09:00+11:00` against `{"type": "datetime", "offset": "required"}`
- **THEN** the value is that instant

#### Scenario: A datetime without one
- **WHEN** the SDK parses `2026-12-08T09:00` against `{"type": "datetime", "offset": "required"}`
- **THEN** it's refused, naming the field and `2026-12-08T09:00+11:00` as the form with an offset

#### Scenario: A malformed offset rule
- **WHEN** a declaration is `{"type": "datetime", "offset": "optional"}`
- **THEN** the schema refuses it
