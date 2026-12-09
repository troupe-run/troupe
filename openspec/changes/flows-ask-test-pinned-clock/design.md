# Design

## Context

Setting a flow checks each ask step's `with` in `core/config/tool_steps.py`, with
`running.recording(name, given, utc_now(), lambda: ZoneInfo("UTC"))`. `utc_now` is
`troupe.core.client.session.utc_now`, imported inside the function, so it's looked up when it's called. A `today`
bound there is the UTC date when the flow is set. `core/runs/plan.py`'s `_utc()` reads the same function. When the
step runs, the ask reads its recommendation again with the session's clock and zone (questions design D5). The test's
`_Clocked` harness sets those to `made.now` and UTC.

`test_flows_ask.py` sets `TODAY = datetime.now(UTC).date()` at import. The two stale-recommendation tests write
`recommendation.answer = TODAY` with `min: "today"`, set the flow (real clock), then ask at `TODAY + 1 day 09:00 UTC`
(pinned clock).

## Goals / Non-Goals

**Goals:** the two tests pass at every hour, in every machine zone, and still fail if a stale recommendation stops
failing the step.

**Non-Goals:** no change to how setting a flow or asking reads its clock or zone.

## Decisions

### D1: The cause is a clock read at import, not a zone

The set-time check is in UTC, and the ask's check is in the pinned UTC zone. No local date is read on either path,
and `TZ=Pacific/Kiritimati` passes on `main`. The failure needs the real UTC date to move between import and the
flow's set. A pytest plugin that moves `troupe.core.client.session.utc_now` one day ahead after collection reproduces
the issue's error on both tests, and only those two.

### D2: Pin the set-time clock with `monkeypatch`, and take `TODAY` from `NOW`

A fixture in the test module sets `troupe.core.client.session.utc_now` to return `NOW` (2026-12-11 09:00 UTC).
`TODAY = NOW.date()`, and the question is asked at `NOW + 1 day`. The set and the ask then each read a fixed instant a
day apart, which is what the tests describe: set today, asked tomorrow.

Alternatives considered:

- *Read `TODAY` inside each test, just before setting the flow.* This narrows the window to milliseconds but doesn't
  close it, and the test would still depend on the real clock.
- *`TZ=UTC` in the harness's environment* (suggested in the issue). The zone isn't the cause (D1), so this changes
  nothing.
- *Give the config set path a clock to inject.* That's a runtime change made only for a test, and the session's
  clock isn't passed to the config decider today. Patching the one function the set path reads is smaller, and it's
  local to the tests that need it.

## Risks / Trade-offs

- The patch relies on `tool_steps` importing `utc_now` when it's called. If someone later binds it at import, the
  patch would stop reaching the set path and the tests would read the real clock again. They'd still pass on most
  days, so a comment at the fixture names the dependency.
