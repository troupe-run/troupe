# Tasks

The owner chose A1 and B1 on 2026-12-06 (#648 questions A and B). The owner chose
tzlocal behind `machine_zone` on 2026-12-06 (#648 question C); #649 builds on it.

## 1. The SDK helpers wait-until needs

- [x] 1.1 `values.place(naive, zone)`, the public form of `_place`, resolving a skipped local time forward by the gap
  and a repeated one to its first occurrence, with `_parse_datetime` using it; and `values.has_offset(text)` (design
  D3, D4). Tests: the existing RFC 5545 datetime tests still pass; `place` on Sydney's 2026-10-04 02:30 and
  2026-04-05 02:30; `has_offset` on `Z`, `+11:00`, none, and a non-datetime.

## 2. wait-until's time rules

- [x] 2.1 `core/tools/wait_until.py`: `start(inputs, now)` and `resume(...)` (D4, D5). Tests, on a fixed
  `Recording`, one per tools spec scenario: a timestamp ahead, a time of day today and in a named zone, passed today
  means tomorrow, exactly at the time doesn't pause, the skipped and repeated Sydney times, a local timestamp in a
  named zone, a past timestamp doesn't pause, and the output and
  `early` on resume.
- [x] 2.2 Cross-input rules (D3): `running.py` dispatches `recording` and `problems` by tool, with defaults;
  `tools.inputs` and config's `flow_problems` both use the step's recording; `wait_until.problems` refuses `zone`
  beside an offset. Tests: tools' "A zone beside an offset is refused" scenarios, via `troupe config set`; a local
  timestamp in a named zone parses in that zone in both config and the run.
- [x] 2.3 The brief's "already due" (D6). Tests: a past timestamp's next step's brief says `Already due … when it
  started`; `wait 0s` and a wait-until reached exactly still read `Due …, carried on …`.

## 3. Making wait-until available, end to end

- [x] 3.1 `core/tools/wait-until.json`, `running.py`'s branch, the flow schema's `tool` description and the
  regenerated `models.py` (D7). Tests: the declaration validates against the schema and reads as tools' "wait-until's
  declaration"; "There are four tool names" (`ask` names `wait` and `wait-until` as available).
- [x] 3.2 End to end through `perform` and `resume`: a flow writer, wait-until, reviewer pauses with the cue the
  pauses spec gives, exits 4, status shows `step 2/3 wait-until: waiting until 2026-12-07 09:00`, resume before
  it's due is refused naming it, and resume once it's due (and with `--now`) carries on. A resume read in another
  zone is due by the instant. Tests: the pauses spec's wait-until scenarios.

## 4. One of several types (owner, 2026-12-06: question A, option 1)

- [x] 4.1 `declaration.schema.json`: a field's `value` is a declaration or a list of two or more from number,
  duration, date, time, datetime and yes-no (D1). Tests: wait-until's declaration validates; a list of one type, and
  a list holding `text`, are refused by the schema.
- [x] 4.2 The SDK's `value_lists.parse_one_of`, and the registry reading a field's types as a tuple, with distinct types checked
  (D1). Tests: tools' "An input of several types takes a value of any of them" scenarios; `2026-02-30T09:00` is
  refused as a datetime that doesn't exist; a declaration listing `time` twice is refused.

## 5. The zone type (owner, 2026-12-06: question B, option 1)

- [x] 5.1 `value.schema.json`'s `declarationZone` and `valueZone`; the SDK's `Zone` and `ZoneValue`, through
  `_load_zone`; `TYPES` with nine names (D2). Tests: value-types' "A zone is an IANA zone name" and "There are nine
  value types" scenarios; a zone value round-trips and validates against the schema.

## 7. The machine's zone (owner, 2026-12-06: question C)

- [x] 7.1 `troupe.platform.zones.machine_zone` (TZ, refused when not an IANA name; otherwise the OS's zone through `tzlocal`),
  `troupe.core.zones` with `environment.zone-unknown` and its error schema branch, and `plan_steps` taking the
  session's clock and a lazy zone (D8). Tests: `test_machine_zone.py`; tools' "A machine whose zone can't be named is
  refused when a step needs it" scenarios in `test_flows_wait_until.py` (the provider pinned to fail) and the CLI
  end to end in `test_flows_pause_end_to_end.py` (`TZ=AEST-10AEDT`: refused, and paused when the step names its zone).
- [x] 7.2 The OS's zone through `tzlocal` (a new dependency, added with `uv lock` alone: one package), and the
  session's zone provider, so tests pin it. Tests: tzlocal's name is the OS's; its failures name none; this machine's
  zone is one the database knows (runs on every CI OS); a session reads its provider's zone, given its env.

## 6. Docs and checks

- [x] 6.1 `docs/stagecraft/build-a-flow.md` ("Wait until a time"), `docs/prompt-book/cli.md` (resume and status show
  a wait-until line), `docs/prompt-book/events.md` (a wait-until pause and its output). Verify: the docs check passes
  (`uv run scripts/check.py`'s docs leg).
- [x] 6.2 Full check: `uv run scripts/check.py` passes, with the full-check slot from the orchestrator.

## Workflow follow-up

- After archiving, edit value-types' Purpose in `openspec/specs/value-types/spec.md` from "the eight types" to "the
  value types".
- After the troupe pull request merges, an infrastructure pull request updates `oob/troupe-spec-purposes.json` with
  value-types' Purpose.
- After the merge, comment on #648 with the PR and the archived change. Check that the issue closed and its card says
  Done.
