# Proposal: wait-until, a flow waits until a time

Issue: troupe-run/troupe#648, slice 3 of 0.6.0 ("Cues", under #640). It builds on #647 (`pause-and-resume`: tool
steps, pausing, `troupe resume`) and #646 (`value-types`). The time rules were decided by the owner on 2026-12-05,
[#640 Q5](https://github.com/troupe-run/troupe/issues/640#issuecomment-7431824218).

## Why

`wait` pauses a flow for a length of time, but a person usually means a time: "wait until 09:00", "wait until the
release on the 12th". #647 built the tool contract, the pause and resume, so `wait-until` is the second tool on them,
and the first whose input takes more than one form and depends on a zone.

## What Changes

- **`wait-until`** becomes available. A step is `{tool: wait-until, with: {until: "09:00"}}`, or
  `until: 2026-12-12T09:00+11:00` (a full timestamp), with an optional `zone: Europe/London`.
- **A time of day** is read in the zone of the machine that records the pause, unless the step names one. The pause
  stores it as an absolute instant, which holds on whichever machine resumes it.
- **A time of day already passed today means the next one.** At 10:00, `until: "09:00"` waits until tomorrow at
  09:00. At exactly the time, it's due and carries on without pausing. On a day the zone skips the time, it waits
  until the same time after the skip (a skipped 02:30 is 03:30). On a day the zone repeats it, it waits until the
  first one (RFC 5545, as the SDK's datetimes already do).
- **A full timestamp** without an offset is read in `zone`, or the recording machine's zone. One **already in the
  past carries on straight away**, and the next step's brief says it was already due.
- **Malformed values are refused when the flow is set or swept**, naming the step, the field and the forms: a time
  of day (`09:00`) or a timestamp (`2026-12-12T09:00`, with an optional offset). An unknown zone is refused, and so is
  `zone` beside a timestamp with an offset, which is ambiguous.
- **The tool contract** lets an input take one of several types: a field's `value` may be a list of type
  declarations whose written forms don't overlap. `until` is `[time, datetime]`. This is additive, since a single
  declaration still validates. Decided by the owner on 2026-12-06 (#648 question A).
- **A `zone` value type** (an IANA zone name) joins the value types, so `zone`'s declaration says what it takes.
  Decided by the owner on 2026-12-06 (#648 question B), revising #640 Q7's eight types.
- **Pausing, resuming, `--now`, status and logs are #647's.** `troupe resume` is refused before the time, naming it
  and `--now`. A waiting performance shows `step 2/3 wait-until: waiting until 09:00`.
- **`wait-until`'s output** is `until` as given (a time of day with the zone it was read in, or a datetime),
  `due` (the instant), `resumed`, and `early`.
- **The machine's zone** gets a platform seam: `TZ` when set (refused when it isn't an IANA name), else the OS's,
  read with `tzlocal`.
  When neither names one, a step that needs it is refused with a new `environment.zone-unknown`, naming the step's
  `zone` and `TZ` as fixes. Decided by the owner on 2026-12-06 (#648 question C).
- **Docs:** build-a-flow, the CLI reference and the events reference.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `tools`: `wait-until` is available beside `wait`; its inputs, its time rules and its output. An input may declare
  one of several types.
- `value-types`: a ninth type, `zone` (owner, 2026-12-06, #648 question B, revising #640 Q7).
- `pauses`: a pause's cue for `wait-until` (the instant worked out from a time of day), and a past timestamp that
  doesn't pause.

## Impact

- `protocol/`: `schemas/tool/declaration.schema.json` (a field's `value` may be a list), `schemas/value.schema.json`
  (the `zone` type). The protocol's next release is a minor bump.
- `packages/troupe-plugin-sdk`: `values` gains the `zone` type, and parsing against a list of declarations.
- `packages/troupe`: `core/tools/wait-until.json` and `core/tools/wait_until.py`; `core/tools/running.py` dispatches
  to it; config's tool-step check takes alternatives and the cross-field rule for `zone`; the brief's "already due"
  wording. Pausing, resume, status and logs already work by tool name.
- `packages/troupe`: `tzlocal` joins its dependencies; `troupe.platform.zones` and `troupe.core.zones`, and the
  session's zone provider; `plan_steps` takes the session's clock and
  zone; `protocol/schemas/error/environment.schema.json` gains `environment.zone-unknown`.
- Docs: `docs/stagecraft/build-a-flow.md`, `docs/prompt-book/cli.md`, `docs/prompt-book/events.md`.
- No spec is added or removed, and no Purpose changes, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json`
  is untouched.
- Out of scope: an agent calling `wait-until` mid-step, which must give a full timestamp with an offset, comes with
  the runner-resume slice (#640 Q5 rule 5).
