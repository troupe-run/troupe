# Proposal: one definition of typed values

Issue: troupe-run/troupe#646, slice 1 of 0.6.0 ("Cues", under #640). The rules were decided by the owner on
2026-12-05: [types](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432029962),
[revision](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432174445),
[yes-no](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432204016) and
[date bounds](https://github.com/troupe-run/troupe/issues/126#issuecomment-7432050282), with the duration form from
scoping question 5 on [#640](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431824218).

## Why

0.6.0 gives values a type in four places: a flow's inputs (#649), tools' inputs and outputs (#647, #648), agents'
declared outputs (#650) and questions' answers (#651, #654). If each slice parsed `1h30m` or `2026-12-24` its own way,
the same value would be accepted in one place and refused in another, and a plugin would have to copy core's rules.
This slice defines the types once, before any of them is used, so every later slice and every plugin shares one
definition.

## What Changes

- **A protocol schema, `protocol/schemas/value.schema.json`**, with two definitions: a **type declaration** (what a
  flow input, tool input, output or question says it takes) and a **typed value** (what's recorded once a value is
  accepted). It covers the eight types: `text`, `number`, `duration`, `date`, `time`, `datetime`, `yes-no` and
  `choice`.
- **Parsing and checking in the SDK, `troupe_plugin_sdk.values`**, standard library only:
  - reading a declaration, refusing a malformed one (an unknown type, an unknown field, `min` above `max`, a choice
    with fewer than two options, a repeated label, an unknown zone);
  - parsing a value as it's given (`12.5`, `1h30m`, `2026-12-24`, `12:00`, `2026-12-24T09:00+11:00`, `yes`, an
    option's label) into a typed value;
  - checking a typed value against a declaration, so a recommendation can be checked when a question is asked;
  - reading and writing the recorded form, checked against the schema.
- **The rules, as decided:** `number` with optional `min`, `max` and `precision` and a display-only `unit`, refusing
  `12 files`; `duration` in `90s`/`10m`/`1h30m`/`2d` form, stored in seconds, with duration bounds; `date` with no
  zone; `time` stored as the local time plus a zone (the declaration's, or the recording machine's); `datetime` as an
  instant, taking the recording machine's zone when it has no offset; bounds of the same type, with `today±Nd` for
  `date` and `datetime`; `yes-no` taking exactly `yes` or `no`, with an optional consequence for each; `choice` with
  two or more options, `several: true` and `other: allowed`.
- **Refusals name the field, the value and what's valid.** A malformed declaration is an error, never a fall-through.
  The SDK's refusal is a structured exception (field, value, problem, what's valid), so each later surface can turn it
  into its own error code.

No user-visible behaviour yet: nothing in core uses the types until the later slices. It's tested on its own.

## Capabilities

### New Capabilities

- `value-types`: the eight types a flow input, tool input or output, agent output or answer can take, how a value of
  each is written, parsed, checked and recorded, and how a declaration or value is refused. The schema is the source
  of truth and the SDK holds the one implementation.

### Modified Capabilities

None. `plugin-sdk`'s and `protocol`'s existing requirements already cover what this adds: an SDK module that imports
nothing of troupe's and depends only on the standard library, and a schema that is strict, draft 2020-12 and carried
by troupe.

## Impact

- `protocol/schemas/value.schema.json` (new), and a row for it in `protocol/README.md`. A protocol change, so the next
  protocol release is a minor bump, as before 1.0.
- `packages/troupe-plugin-sdk/src/troupe_plugin_sdk/values.py` (new), its tests, and the SDK's README.
- Tests that need a zone run on Windows, which has no zone database of its own: `tzdata` joins the workspace's dev
  dependencies (design D9). The SDK still declares no dependencies.
- A new spec, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json` gains `value-types`' Purpose in a pull
  request merged after this one.
- Out of scope: where the types are used (flow inputs, tools, questions, agent outputs, each in its own slice), and
  predefined reusable answer types such as risk ratings (a follow-up Feature).
