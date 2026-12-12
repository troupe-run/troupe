# Design: run-limits

## Context

See proposal.md, "Why". The current state:

- `RunLimits` (`core/runners/limits.py`) holds nine limits with defaults from `core/defaults.py`. `run_actor`
  takes one, and `Backends.limits` is the only place production code could pass it, but it's always None. So
  every run uses the defaults. `RunLimits.to_data()` is recorded as `Run.Ended.limits`, values only.
- `parts.remaining` gives a later part of a paused run the run timeout less the time its earlier parts ran
  (runner-resume design D9). It works from `backends.limits` again, not from anything recorded.
- Question limits (`core/questions/limits.py`) already resolve step → actor → theatre → built-in, parse durations
  through the value types (`values.parse` of a `duration` declaration), refuse a malformed value with `Malformed`
  (problem and valid form), and record each setting's source. Config checks them with
  `kind_checks.question_settings_problems`. This change follows that model.
- The settings seam (`core/settings.py`) reads one boolean from `TROUPE_SETTING_<NAME>`, and refuses a malformed
  one with `settings.invalid-value`. The policy seam (`core/policy.py`) reads `TROUPE_POLICY_<NAME>` the same way.
- `Run.Started` already records a resolved value with its source: `on_context_full` (`{value, source}`).
- Carrying a flow on (`carry_on.remaining`) plans the remaining steps with config as at the performance's start,
  and reads the direction and inputs that `Performance.Started` recorded.
- Each runner's own stop of its engine assumes the host's cancel grace is 10 s: the Claude Code runner stops
  Claude Code with a 5 s grace (`CLAUDE_STOP_GRACE_SECONDS`, "under the default RUNNER_CANCEL_GRACE_SECONDS (10)").

## Goals / Non-Goals

**Goals:**
- Every limit in the issue resolves through #752's layers, with its source, and each run records what applied.
- One resolver, called at planning (so perform and `perform --rehearse` refuse the same things before anything is
  recorded), whose result is recorded on `Run.Started` and reused by every later part of that run.
- Every message about a limit names how to change it.

**Non-Goals:**
- Per-machine limits (git, worktree, lock, scratch, warm-up): #749. Runner network and model-load limits: #750.
- Recording an actor's `model` that beat `TROUPE_RUNTIME_<NAME>_MODEL`, and the CI check that every default is
  settable or listed as internal: #751. This change records overridden environment values for run limits only.
- House config (`~/.troupe/`, #63) and policy files (#71). The environment is the only source below config here.
- Making `max_message_bytes` and `event_max_bytes` settable. They bound the protocol, not the run's work; a runner
  is told `eventMaxBytes` in `run/start`, and changing it per actor gains nothing. They stay built-in and are
  recorded with source `default`. #751 lists them as internal.

## Decisions

### D1. The config shape: a `runs` group at three layers

A `runs` group, closed (`additionalProperties: false`), on:

- the theatre: `theatre.runs`;
- an actor: `actors.<name>.runs`;
- a flow's actor step: `flows.<name>.steps[i].runs`.

It isn't on a tool step: a tool step starts no runner, and an `ask` step's `timeout` already means the question's
limit. Putting the run limits in their own group keeps that `timeout` and an actor step's run timeout from being
two meanings of one name at the same level, and matches the existing `questions` group.

| Field | Form | `RunLimits` field | Default |
|---|---|---|---|
| `timeout` | duration | `run_timeout` | 1h |
| `startTimeout` | duration | `start_timeout` | 30s |
| `silenceAnnounce` | duration | `silence_announce` | 30s |
| `cancelGrace` | duration, at least 10s (D6) | `cancel_grace` | 10s |
| `transcriptMax` | size | `transcript_max_bytes` | 1GiB |
| `stderrMax` | size | `stderr_max_bytes` | 1MiB |
| `failFastOnAuthRetry` | boolean | `fail_fast_on_auth_retry` | true |

Alternatives: flat fields on the actor (`runTimeout:`), rejected because a flow step already has `timeout` for an
ask, and the actor already groups question settings under `questions`. Seconds as numbers, rejected because the
question settings already take the value types' duration form, and `2h` reads better than `7200`.

### D2. The forms: durations, sizes and booleans, one parser for every layer

- **Duration:** the value types' duration form (`90s`, `10m`, `1h30m`, `2d`), longer than zero: the parse
  `core/questions/limits.seconds` already does, without `never`. A run without a time limit isn't offered: the
  constraints say never wait indefinitely.
- **Size:** a whole number and a binary unit, `B`, `KiB`, `MiB` or `GiB`, such as `512MiB`; larger than zero. The
  value types have no size, and a limit-only form keeps that out of the typed-value protocol. Decimal units
  (`MB`) are refused rather than guessed at, with the fix naming `MiB`.
- **Boolean:** YAML `true`/`false` in config; exactly `true` or `false` in the environment, as the settings seam
  already takes.

One module, `core/runners/limit_settings.py`, holds the field table (D1), the parsers, and `Malformed` (as the
question limits' is: problem and valid form, never repeating the value). Config checks, the environment reader
and the flag parser all call it, so a form is checked one way everywhere.

### D3. Resolution: each limit on its own, nearest layer first

`core/runners/limit_layers.resolve(layers, env, flag) -> ResolvedLimits` takes, per limit, the first layer that sets it:
flag (run timeout only), step, actor, theatre, environment, else the default. Each `ResolvedLimit` holds
`value`, `source` (`flag`, `step`, `actor`, `theatre`, `env`, `policy`, `default`, or `caller` for a Python
caller's own `RunLimits`, which no command gives), `set_by` (the config path, the variable or `--timeout`, so a
later part's message can say how to change it from the record alone) and `env`: the environment's parsed value when
the environment set it and a nearer layer won, else None. Policy caps it last (D7). The result builds the
`RunLimits` the host runs under; `max_message_bytes` and `event_max_bytes` are always the defaults.

Each limit resolves independently, as question settings do (#652): an actor that sets only `timeout` still takes
the theatre's `transcriptMax`.

Where it runs: `plan.py` reads each step's three config layers into the plan (as `Asking` reads question layers).
Perform resolves each actor step once it has the session's environment and the request's flag, before anything is
recorded, so a malformed layer refuses the whole performance (as any planning refusal does) and rehearse refuses
it too. A malformed config value can only be there by a hand edit the sweep hasn't refused yet, or a merge; it's
still refused here, naming the config path.

The layer-picking is shared with an actor run's pass-through list (env-passthrough design D3, which merged first):
`core/layers.nearest(layers, env)` takes the first of the layers that sets a value, read lazily so nothing past
the winner is parsed, else the environment's setting, and gives its source, `set_by` and the environment's value
when a nearer layer won, or None for the caller's default. `limit_layers.resolve` and `passthrough.resolve` both
use it. Parsing, malformed values and policy stay with each value.

### D4. `perform --timeout`: a request parameter

- CLI: `troupe perform <name> --timeout <duration>`. It's passed through as text: the CLI is thin.
- Request: `PerformRequest.timeout: str | None` (`"timeout"`). The core parses it with D2's duration parser and
  refuses a malformed one with `performance.timeout-refused`, naming `--timeout`, what's valid and an example,
  before anything is recorded. Like `status --limit`, it's a parameter of this command, not a setting: the settings
  spec's "never from a request" stays as it is.
- It applies to every actor step the performance runs, with source `flag`.
- `Performance.Started` records it as `timeout`, in seconds, when perform was given one.
  `carry_on.remaining` reads it back, so a flow carried on by approve or resume keeps the same per-run value.
  Approve and resume take no `--timeout` of their own in this change.

### D5. The environment: `TROUPE_SETTING_RUN_*`, through the settings seam

The settings seam gains the seven run limits, named after `runs`' fields in capitals with words split:
`TROUPE_SETTING_RUN_TIMEOUT`, `..._RUN_START_TIMEOUT`, `..._RUN_SILENCE_ANNOUNCE`, `..._RUN_CANCEL_GRACE`,
`..._RUN_TRANSCRIPT_MAX`, `..._RUN_STDERR_MAX`, `..._RUN_FAIL_FAST_ON_AUTH_RETRY`. An unset or empty variable is
absent. A malformed one is `settings.invalid-value`, naming the variable, the value and what's valid. The seam reads
them from the session's environment only, as it reads `mark_merges_resolved`. It's read for every perform, approve
and resume that starts an actor run, so a malformed variable fails those commands even when a nearer layer would
have won, as `mark_merges_resolved` fails any command that uses config (mark-config-resolved design D7): a typo
never hides.

### D6. The cancel grace: a floor, not a field in `run/start`

The cancel grace takes a value of at least `RUNNER_CANCEL_GRACE_FLOOR_SECONDS = 10.0`, the default, and a lower one
is refused as malformed ("is below the floor of 10s, which every runner's own stop of its engine assumes").

Why a floor: each runner sizes its engine's stop to finish inside the host's grace. A shorter host grace kills the
runner while its engine is still stopping, which can leave the engine's processes to the kill and its last events
unsent. A longer one is always safe. A floor needs no protocol change and no runner change.

Alternative: send `cancelGrace` in `run/start` and have each runner size its own stop from it. That lets a person
lower the grace safely, but changes the runner protocol and every runner (five in `plugins/`) for a value nobody has
asked to lower. It can come later without breaking anything: the floor would then be lowered.

### D7. Policy caps every layer

The owner chose this on 2026-12-11 (through the coordinator):

- Ceilings come through the policy seam, from the environment (`policy.read_run_ceilings`), one per duration and
  size limit, named after the limit: `TROUPE_POLICY_MAX_RUN_TIMEOUT`, `TROUPE_POLICY_MAX_START_TIMEOUT`,
  `TROUPE_POLICY_MAX_SILENCE_ANNOUNCE`, `TROUPE_POLICY_MAX_CANCEL_GRACE`, `TROUPE_POLICY_MAX_TRANSCRIPT`,
  `TROUPE_POLICY_MAX_STDERR`; and `TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY` (true: no layer may turn it off).
  Each takes its `runs` field's form, floor included, so a cancel-grace ceiling below 10s is malformed. Malformed:
  `policy.invalid-value`. Every one is read at perform's start, as the environment's settings are (D5).
- A value a person set (flag, step, actor, theatre, env) beyond its ceiling is refused with
  `policy.limit-exceeded`, naming the layer's path or variable, the value, the ceiling and its variable, as
  `policy.compaction-forbidden` refuses an actor that asks for what policy forbids. Never clamped silently.
- A default beyond a ceiling, or a Python caller's own limit (D8), takes the ceiling, recorded with source
  `policy` and the policy variable as what set it.

`resolve` takes the ceilings as an argument and caps each limit after its layer is chosen, so a layer nearer than
the one beyond the ceiling, within it, is never refused. perform reads the settings and the ceilings together
(`run_limits.read_env`).

### D8. What a run records

`Run.Started` gains the required `limits`, and `Run.Ended.limits` takes the same shape:

```json
"limits": {
  "run_timeout": {"value": 10800, "source": "flag", "set_by": "--timeout", "env": 7200},
  "start_timeout": {"value": 30, "source": "default"},
  "transcript_max_bytes": {"value": 536870912, "source": "actor", "set_by": "actors.coder.runs.transcriptMax"},
  "max_message_bytes": {"value": 67108864, "source": "default"}
}
```

All nine limits, always, as #752 rejected recording only non-default ones. Keys stay `RunLimits`' field names (in
the run events' snake case); values are seconds and bytes, as now. `env` is present only when the environment set the
limit and a nearer layer won (`openspec/config.yaml`: an override of the environment is never silent). A tool
step's run records no limits, as it records no `on_context_full`.

A later part of a paused run reads the limits its `Run.Started` recorded, and `parts.remaining` subtracts from the
recorded run timeout. `Backends.limits` stays as the tests' own limits, but it stands in for the built-in defaults
(the bottom layer, source `caller` where a value differs from the default) rather than winning over resolution:
the host's tests keep their short limits, and every layer above still resolves and refuses as it would in
production, so a test of a config, environment or flag value runs the same path a person's perform does.

A run paused before this change has a `Run.Started` without `limits`. Resume refuses it with `run.cannot-carry-on`
(`missing: ["limits"]`), whose fix is to discard the performance and perform it again, rather than guess limits it
never recorded (owner, 2026-12-11, under the pre-1.0 rule that an old run may be refused with a clear error and fix).
A policy ceiling lowered while a run waits holds its recorded limits as at any start (D7), before anything is
recorded: a recorded value a person set (`flag`, `step`, `actor`, `theatre` or `env`) beyond it refuses the resume
with `policy.limit-exceeded`, whose fix is to raise the ceiling or discard the performance, since a config edit
doesn't reach a recorded limit; a recorded default, caller's value or earlier ceiling beyond it takes the ceiling,
with source `policy`. perform's `_ready` reads the recorded limits for the step it carries on, and
`limit_layers.capped` holds them, the same check `resolve` makes.

### D9. Messages that say how to change a limit

The `run.timeout`, `run.transcript-too-large` and `runner.start-timeout` errors gain the limit's source in their
details (`source`, plus `path` or `variable`), and their fix names how to change it, from the source:

- `flag`: "Run it again with a longer --timeout."
- `step`, `actor`, `theatre`: "Raise it with troupe config set <path>=<value>, or run it again with --timeout
  <value>" (the flag only for the run timeout). The path is the one that set it.
- `env`: "Raise TROUPE_SETTING_RUN_TIMEOUT, or set <actor path> ...".
- `default`: "Set <actor path> (or theatre.runs.timeout for every actor), or run it again with --timeout."

The fix is built by one function from `ResolvedLimit`, so every message says it the same way. `outcome.py` gets
the resolved limits through `RunFacts`, which already carries `RunLimits`; `host.py`'s start-timeout message gets
them through `run_actor`'s argument.

### D10. Docs

The user docs' limits table lists each run limit, its default, its `runs` field, its variable, and for the run
timeout `--timeout`. If #748 (the docs table) hasn't landed, this change adds the table's "how to change it" column
itself, and the PR body says what #748 should take from it.

## Risks / Trade-offs

- [A malformed `TROUPE_SETTING_RUN_*` fails every perform, even when config sets that limit] → Intended (D5): a
  typo never hides. The error names the variable and that unsetting it is the fix.
- [Theatre config sets a limit that one machine's policy forbids] → That machine refuses with the ceiling named
  (D7); the person adjusts policy or config. Clamping would run the actor under a limit nobody chose.
- [`Run.Started` grows a required field, so every test fixture that builds one changes] → Pre-1.0 rule: required
  everywhere, no optional form. Fixtures build it through one helper.
- [#657 also touches run start] → Built from main, rebased when #657 merges (coordinator tells this worktree).

## Migration Plan

Pre-1.0: no old records to read (`openspec/config.yaml`). The commit's `BREAKING CHANGE:` footer puts the
breaking schema changes in `protocol/CHANGELOG.md` (release-please writes it). Rolling back is reverting the change.
