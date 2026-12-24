# Design: silence counts only the runner

## Context

See proposal.md, "Why". The run host (`core/runners/host.py`) keeps `last_event`, a `time.monotonic()` reading set
when its `_Run` is built and again as each event is taken. A watchdog task, started once the handshake is done,
polls every 50 ms and announces `run.silent` once `now - last_event` reaches `silence_announce`. Events are read
one line at a time in `_Run.read()`, and each event's `on_event` callback is awaited before the next line is read.

So `now - last_event` holds two spans that are troupe's, not the runner's: everything from `_Run`'s construction to
the runner's first event (state directory, resumed conversation, `effect.before()`, `audit.before()`, starting the
process, the handshake), and each awaited `on_event` (the recorder appends the event to the store).

## Goals / Non-Goals

**Goals:** silence measures the runner alone, for every run, whatever its caller does in `on_event`; the CI flakes
stop because their cause is gone, not because a test looks away.

**Non-Goals:** the run timeout stays a wall-clock limit on the whole supervised run (the spec's "still going when its
run timeout passes"). The start timeout keeps covering the handshake. What resets the silence doesn't change.

## Decisions

### D1. Silence is the time troupe has spent waiting to read from the runner since its last event

A `SilenceClock` (`core/runners/silence.py`, its own module so host.py stays under its size limit and the clock
is unit-tested with a fake time) keeps the seconds waited in finished reads since the runner was last heard, and when
the read under way began. `_Run.read()` wraps each `read_line` in `silence.waiting()`, which counts the wait however
the read ends (a long-line violation, a cancel). Taking an event calls `silence.heard()`, before the caller's
`on_event`. The watchdog's silence is `silence.seconds(now)`: finished waits plus the open one. `last_event` goes.

Supervision calls `heard()` as it starts, once the handshake is done: the handshake's waits are bounded by the
start timeout, and the run is going only once run/start is answered. Before this, the watchdog's first look counted
the setup and the handshake both.

A line that was already in the pipe while troupe was busy is read at once, so it adds almost nothing: the runner
wasn't silent, troupe was.

Alternatives:
- *Reset `last_event` when the watchdog starts, and after each `on_event`.* Fixes both spans seen, but by listing
  them: the next await added between reads (a slow mask, a store write for an oversized event) brings it back.
  Counting reads covers the class.
- *Raise the harness's 10 s threshold.* Hides it in tests only; a real run on a slow disk is still told its runner
  went quiet while troupe was the one busy.
- *Pick notices by code in the tests.* Loosens the tests the issues ask to keep exact.

### D2. A transcript record or a response still doesn't reset it

Only an event resets `waited`, as before: a runner that streams transcript records but no events for the threshold
is still announced. The time spent waiting for those records counts, since troupe was waiting on the runner.

### D3. The notice's `seconds` is the counted silence

`problem` and `details.seconds` report D1's figure, which is the runner's silence. Nothing reads them as wall time.

### D4. Tests that count notices name them on failure

The ask and wait-for tests that unpack exactly one `Run.Noticed`, or compare log kinds, put the notices' codes and
problems in the assertion message (contributing/testing.md), so if a different notice ever turns up the failure says
which. They stay exact.

## Risks / Trade-offs

- [The cause is inferred, not seen: no failure logged its notice] → `run.silent` is the only notice the code can
  raise on those paths that depends on timing alone (`run.scratch-not-removed` needs a held file, and #914's scratch
  is removed long after the runner exited); the host tests reproduce both spans deterministically; D4 names the
  notice if one ever recurs.
- [A runner whose lines troupe is slow to read is never reported] → it isn't silent: its lines are waiting. Slow
  handling of events is troupe's to show, not the runner's.
