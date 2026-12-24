# Proposal: silence counts only the runner

Issues: troupe-run/troupe#914, troupe-run/troupe#820 and troupe-run/troupe#860, three Windows CI flakes with one
cause.

## Why

Each flake recorded one notice more than its test expects: a second `Run.Noticed` on an ask's run (#914, #820), a
`run-notice` among a wait-for run's resumed leg (#860). Each test ran three to four times slower than usual, on a
loaded Windows runner, and none of their logs names the notice.

The notice is `run.silent`, and troupe raised it wrongly. The actor-runners spec says the host announces "when no
event has arrived for the silence threshold": a *runner* that sends nothing. The run host's clock instead starts when
it sets the run up and runs on while troupe does its own work and isn't reading from the runner at all:

- before the runner starts: making the run's state directory, writing a resumed conversation, the effect check's
  and the audit's snapshots (git calls), starting the process and the handshake;
- after each event: the caller's `on_event`, which records the event in the event store, while the runner's next
  lines wait unread in the pipe.

The watchdog starts only after the handshake, so its first look already counts all of the first. On a fast machine
that's well under the threshold; on a loaded Windows runner it isn't, and the test harness's threshold is 10 s.
Every run is exposed, not only asks and wait-fors: those tests are just the ones that count their notices.

## What Changes

- The silence threshold counts only time troupe spends waiting for the runner's next message since its last event.
  Time troupe spends on its own work (setting up and starting the run, recording an event) is never the runner's
  silence.
- What counts as the runner being heard from doesn't change: an event resets the silence, and a transcript record or
  a response doesn't.
- The tests that count a run's notices say which notices they got when the count is wrong (#820's "Done when"), so a
  failure names its cause.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `actor-runners`: "Silence and retries are announced, never waited out silently" says that only time spent waiting
  for the runner counts towards the silence threshold.

## Impact

- `packages/troupe/src/troupe/core/runners/host.py`: the run host's silence clock and its watchdog.
- Tests: `integration/test_run_host.py` (a slow audit snapshot and a slow `on_event` raise no `run.silent`; a quiet
  runner still does), and the notice assertions in `test_flows_mid_step_ask.py` and `test_flows_mid_step_wait_for.py`.
- No protocol, config, event or CLI change. `contributing/runners.md`'s line on `run.silent`, if it says how silence
  is measured.
- Not landing, gates, flow steps or roles.
