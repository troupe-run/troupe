# Proposal: run-limits: run limits users can set, starting with the 1-hour run timeout

Issue: troupe-run/troupe#753. The design is fixed by Decision
[#752](https://github.com/troupe-run/troupe/issues/752#issuecomment-7586147770) (closed by the owner, 2026-12-10).
Its binding points are the layer order, `perform --timeout` as a command parameter, per-machine limits from the
environment, recording every limit's value and source, and refusing malformed values.

## Why

`RUN_TIMEOUT_SECONDS = 3600` (`core/defaults.py`) ends any longer run as `timed-out`, and nothing a user can reach
changes it: production code never passes `RunLimits` (`Backends.limits` is always None). Long Claude Code tasks hit
it. The error then tells the user to "raise RUN_TIMEOUT_SECONDS", a Python constant
(`core/runners/outcome.py`, `core/runners/host.py`). The actor-runners spec says each limit is "overridable by
the caller", but that's true only for Python callers.

## What Changes

- **A run's limits resolve through layers**, each limit on its own: `perform --timeout` (run timeout only) >
  the flow step's `runs` > the actor's `runs` > the theatre's `runs` > the environment (`TROUPE_SETTING_RUN_*`) >
  troupe's built-in default. Only an absent value falls through. Policy caps every layer (how, pending the owner's
  answer on the cap's source: see design D7).
- **The limits users can set** (in this order of building): the run timeout, the transcript cap, the start
  timeout, the silence announcement, failing fast on an authentication retry, the standard-error cap, and the cancel
  grace. The cancel grace can be raised, never set below a floor of 10 s, which is what every runner's own stop
  assumes (design D6). The maximum message and event sizes stay built-in: they're protocol limits, not run
  limits, and are recorded with source `default`.
- **Config shape:** a `runs` group on the theatre (`theatre.runs`), on an actor (`actors.<n>.runs`) and on a flow's
  actor step (`steps[i].runs`). The fields are `timeout`, `startTimeout`, `silenceAnnounce`, `cancelGrace` (durations
  such as `2h`), `transcriptMax`, `stderrMax` (sizes such as `512MiB`) and `failFastOnAuthRetry` (a boolean).
  `troupe config set` and the hand-edit sweep check them as they check every field.
- **`troupe perform --timeout <duration>`** sets the run timeout of every actor run the performance starts. It's a
  request parameter, as `status --limit` is, and never a setting. A flow carried on by `approve` or `resume` keeps
  it: `Performance.Started` records it.
- **What a run records:** `Run.Started` records every limit's value and source (`flag`, `step`, `actor`,
  `theatre`, `env` or `default`). Where an explicit layer beat an environment value, it also records the
  environment's value. `Run.Ended`'s `limits` carries the same shape. A paused run's later parts run under the
  limits its start recorded, so editing config or the environment while it waits doesn't change them.
- **Messages that name what a user can change:** `run.timeout`, `run.transcript-too-large` and
  `runner.start-timeout` name the value, where it came from and how to change it (`--timeout`, or the `runs` field
  and `TROUPE_SETTING_*` variable), never a Python constant.
- **Malformed values are refused, never a fall-through:** a bad duration or size, an unknown field in `runs`, a
  cancel grace below its floor, or a malformed `TROUPE_SETTING_RUN_*` variable. The error names the input, the
  value (unless it's secret), what's valid and the fix. `perform --timeout` is checked before anything is recorded.
- **Docs:** the limits table in the user docs lists each limit, its default, and how to change it. If #748 hasn't
  landed when this does, this change adds the "how to change it" column, and the PR says what #748 should pick up.
- **BREAKING** (protocol, under the pre-1.0 rule in `contributing/releasing.md`):
  - `run-ended.schema.json`'s `limits`: each limit becomes `{value, source}`, plus `env` when it overrode one;
  - `run-started.schema.json` gains the required `limits`;
  - `performance-started.schema.json` gains `timeout` when perform was given one;
  - the perform request gains `timeout`;
  - the theatre, actor and flow config schemas gain `runs`;
  - new codes: `run.limit-invalid` (a malformed config limit perform reaches), `performance.timeout-refused` (a
    malformed `--timeout`, design D4) and `policy.limit-exceeded` (a set value beyond policy's ceiling, design D7).

## Capabilities

### New Capabilities

- `run-limits`: how each limit a run is held to resolves through the flag, config and environment layers, capped
  by policy, what's refused, and what a run records about its limits. It holds `troupe perform --timeout` too.

### Modified Capabilities

- `actor-runners`: "Every limit is a named setting" now reaches users, not only Python callers. The run timeout's
  and transcript limit's errors name how to change the limit. The cancel grace has a floor.
- `settings`: the environment source also takes durations, sizes and booleans for run limits
  (`TROUPE_SETTING_RUN_*`). Settings still never come from a request.
- `performances`: `Performance.Started` records perform's `--timeout`, which carrying a flow on uses.
- `config`: the theatre, an actor and a flow's actor step take a `runs` group, checked when set and when read.

## Impact

- **Code:** `core/runners/limits.py` (resolution and sources), a new `core/runs/run_limits.py` or similar for the
  layers, `core/runs/plan.py` (each step's `runs` layers), `core/runs/perform.py`, `parts.py`, `carry_on.py`
  (limits from the recorded start), `core/runners/outcome.py` and `host.py` (messages), `core/settings.py`
  (`TROUPE_SETTING_RUN_*`), `core/defaults.py` (the cancel-grace floor), the config kind checks, the CLI parser,
  `core/client/messages.py`.
- **Protocol:** the schemas above, plus `protocol/CHANGELOG.md`.
- **Docs:** `docs/` limits table and `runs` fields; `contributing/runners.md`.
- **Overlap:** #657 (wait-for) also touches run-start code. This change is built from main and rebased once #657
  merges. #749, #750, #751 and #754 build on the layering this change adds.
