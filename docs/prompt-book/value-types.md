---
title: Value types
description: The nine types a flow input, an output or an answer can take, and every field each type's declaration takes.
status: written
prerelease: false
---

Wherever troupe takes a typed value, you declare its type: a flow's
[inputs](../stagecraft/build-a-flow.md#inputs-and-references), an actor's
[outputs](../stagecraft/build-a-flow.md#an-actors-outputs), and the answer to a
[question](../stagecraft/build-a-flow.md#ask-a-question). A declaration is an object with a `type` and that type's
own fields:

```yaml
inputs:
  reviewers:
    type: number
    precision: 0
    min: 1
    max: 5
```

troupe checks a declaration when config is set or read. A declaration with a field its type doesn't take, a bound
that isn't a value of its type, or `min` above `max` is refused, naming the field, the value and what's valid. It's
never ignored or replaced by a default. A value given for a declaration is checked against it the same way, and
recorded as a typed value: its type and its value in one form, so equal values are recorded alike.

The types and their fields are defined once, in troupe's protocol, in
[`value.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/value.schema.json), and this
page is generated from it. Each type below lists its declaration's fields, and what troupe records for a value.

## The types

<!-- generated: value-types (from protocol/schemas/value.schema.json; regenerate with `uv run scripts/docs_reference.py`) -->
What a place takes: one of the nine types, with that type's own fields. A field the type doesn't take, a bound that isn't a value of the type, or min above max is refused, never ignored.

### `text`

Any text that isn't blank.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"text"` | Yes | Always `text`. |

**Recorded:** The text, as given.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"text"` | Yes | Always `text`. |
| `value` | string | Yes | The text, as given: not blank. |

### `number`

A bare decimal number, never rounded.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"number"` | Yes | Always `number`. |
| `precision` | integer | No | Decimal places a value may have: 0 means a whole number. Absent: any number of places. |
| `min` | number | No | The smallest value accepted, which must fit precision. Absent: no lower bound. |
| `max` | number | No | The largest value accepted, at least min, which must fit precision. Absent: no upper bound. |
| `unit` | string | No | A label for display only, such as files or %. A value with a unit attached is refused. Absent: no unit is shown. |

**Recorded:** The number, an integer when it's whole. It must be one a JSON number holds exactly: a whole number within ±9007199254740991, or a decimal its shortest form gives back (about 15 significant digits); anything else is refused, never rounded.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"number"` | Yes | Always `number`. |
| `value` | number | Yes | The number, an integer when it's whole. |

### `duration`

A length of time in the duration form.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"duration"` | Yes | Always `duration`. |
| `min` | [Duration](#duration-form) | No | The shortest duration accepted. Absent: no lower bound. |
| `max` | [Duration](#duration-form) | No | The longest duration accepted, at least min. Absent: no upper bound. |

**Recorded:** The length in whole seconds, so 90m and 1h30m are both 5400.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"duration"` | Yes | Always `duration`. |
| `value` | integer | Yes | The length in whole seconds. |

### `date`

A calendar date with no zone.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"date"` | Yes | Always `date`. |
| `min` | [Date](#date-form) or [Today-relative bound](#today-relative-bound-form) | No | The earliest date accepted: a date, or today-relative. Absent: no lower bound. |
| `max` | [Date](#date-form) or [Today-relative bound](#today-relative-bound-form) | No | The latest date accepted: a date, or today-relative. Absent: no upper bound. |

**Recorded:** The date, with no zone.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"date"` | Yes | Always `date`. |
| `value` | [Date](#date-form) | Yes | A calendar date, YYYY-MM-DD, with no zone. It must exist: 2026-02-30 is refused. |

### `time`

A time of day, recorded with a zone: this declaration's, or the recording machine's.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"time"` | Yes | Always `time`. |
| `zone` | [Zone](#zone-form) | No | The zone a value is in. Absent: the recording machine's zone. |
| `min` | [Time of day](#time-of-day-form) | No | The earliest time of day accepted, compared as a local time. Absent: no lower bound. |
| `max` | [Time of day](#time-of-day-form) | No | The latest time of day accepted, at least min: a window can't wrap past midnight. Absent: no upper bound. |

**Recorded:** The local time, with seconds, and the zone it's in.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"time"` | Yes | Always `time`. |
| `value` | string | Yes | The time, HH:MM:SS on a 24-hour clock, in zone. |
| `zone` | [Zone](#zone-form) | Yes | An IANA zone name, such as Europe/London or UTC. |

### `datetime`

An instant.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"datetime"` | Yes | Always `datetime`. |
| `min` | [Datetime](#datetime-form) or [Today-relative bound](#today-relative-bound-form) | No | The earliest accepted: a datetime (compared as an instant), or today-relative (compared with the value's date in the recording zone). Absent: no lower bound. |
| `max` | [Datetime](#datetime-form) or [Today-relative bound](#today-relative-bound-form) | No | The latest accepted: a datetime (compared as an instant), or today-relative (compared with the value's date in the recording zone, so the whole day is included). Absent: no upper bound. |
| `offset` | `"required"` | No | required: a value given without an offset is refused, rather than read in the recording machine's zone. Absent: a value may leave its offset out. |

**Recorded:** The instant, with seconds and the offset it was recorded with.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"datetime"` | Yes | Always `datetime`. |
| `value` | string | Yes | The instant, YYYY-MM-DDTHH:MM:SS with the offset it was recorded with, such as +11:00. |

### `zone`

An IANA zone name the zone database knows, matched with its case. Takes no other field.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"zone"` | Yes | Always `zone`. |

**Recorded:** The zone, by the name the zone database lists it under.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"zone"` | Yes | Always `zone`. |
| `value` | [Zone](#zone-form) | Yes | An IANA zone name, such as Europe/London or UTC. |

### `yes-no`

yes or no only, with no aliases and no free text.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"yes-no"` | Yes | Always `yes-no`. |
| `consequences` | object of `yes` ([Consequence](#consequence-form)), `no` ([Consequence](#consequence-form)) | No | What each answer does. Absent: neither answer says. |

**Recorded:** The answer.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"yes-no"` | Yes | Always `yes-no`. |
| `value` | one of `"yes"`, `"no"` | Yes | yes or no. |

### `choice`

One of two or more options, by label, or several of them, or free text when other is allowed. Labels differ even ignoring case.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"choice"` | Yes | Always `choice`. |
| `options` | list of [Option](#option-form) | Yes | A list of at least 2. Each: One of a choice's options. |
| `several` | boolean | No | true: one or more options may be chosen. Absent or false: exactly one. |
| `other` | `"allowed"` | No | allowed: free text may be given instead of an option. Absent: only the options are accepted. |

**Recorded:** The chosen options' labels, in the order they're declared (one, without several), or free text given instead of an option.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `type` | `"choice"` | Yes | Always `choice`. |
| `value` | list of [Label](#label-form) | No | The chosen labels. Absent exactly when other is present. |
| `other` | string | No | Free text given instead of an option. Absent exactly when value is present. |

### Output declaration

An output an actor declares: a type declaration, with whether it must be set and what it holds. Any field the type doesn't take, other than required and description, is refused.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `required` | boolean | No | Whether the run must set it. Absent: it must. |
| `description` | string | No | What the output holds, for the agent and for people reading the actor. Absent: nothing is said. |

### Forms

#### Duration form

One or more parts, each a whole number of up to 9 digits and a unit, from d (days), h, m and s, each unit at most once and in that order: 90s, 10m, 1h30m, 2d. Up to 9 digits keeps every duration's seconds exact in any JSON reader.

#### Date form

A calendar date, YYYY-MM-DD, with no zone. It must exist: 2026-02-30 is refused.

#### Today-relative bound form

today, today+Nd or today-Nd, with N up to 9 digits: a date worked out from the recording machine's clock and zone when the value is given or checked, never when the declaration is read.

#### Time of day form

HH:MM or HH:MM:SS on a 24-hour clock, with no date and no zone.

#### Datetime form

YYYY-MM-DDTHH:MM, with optional :SS and an optional offset (Z or ±HH:MM). Without an offset it takes the recording machine's zone, and a local time that zone skips or repeats is refused.

#### Zone form

An IANA zone name, such as Europe/London or UTC.

#### Label form

An option's label, as it's shown and typed: one line, not empty, with no control character and no surrounding whitespace.

#### Consequence form

What an answer does, such as "merges the PR": one line, not empty, with no control character and no surrounding whitespace.

#### Option form

One of a choice's options.

| Field | Holds | Required | What it is |
|---|---|---|---|
| `label` | [Label](#label-form) | Yes | An option's label, as it's shown and typed: one line, not empty, with no control character and no surrounding whitespace. |
| `consequence` | [Consequence](#consequence-form) | No | Absent: the option says nothing about what choosing it does. |
<!-- end generated: value-types -->
