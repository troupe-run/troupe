# run-limits Specification

## Purpose

Capability: `cap:actor-runners`, `cap:config`, `cap:settings`

Defines how each limit an actor's run is held to resolves through the per-run flag, the flow step, the actor, the
theatre, the environment and troupe's default, capped by policy; what's refused; and what a run records about the
limits it ran under.

## Requirements

### Requirement: Each run limit resolves through the layers on its own
Each settable run limit SHALL take the value of the first layer that sets it: perform's `--timeout` (run timeout
only), the flow step's `runs` (and, for the run timeout, the step's `timeout`), the actor's `runs`, the theatre's `runs`, the environment, else troupe's built-in
default. Each limit SHALL resolve independently of the others. Only an absent value SHALL fall through.

#### Scenario: The actor's timeout beats the theatre's
- **WHEN** the theatre sets `runs.timeout` to `2h` and the actor sets `runs.timeout` to `3h`, and the actor is
  performed
- **THEN** its run's timeout is 10800 seconds, with source `actor`

#### Scenario: The theatre's value beats the environment's
- **WHEN** `TROUPE_SETTING_RUN_TIMEOUT` is `30m` and the theatre sets `runs.timeout` to `2h`
- **THEN** the run's timeout is 7200 seconds, with source `theatre`

#### Scenario: The flag beats every layer
- **WHEN** a flow step sets `timeout` to `2h` and the person runs `troupe perform <flow> --timeout 4h`
- **THEN** that step's run's timeout is 14400 seconds, with source `flag`

#### Scenario: Limits resolve one by one
- **WHEN** the actor sets only `runs.timeout` and the theatre sets only `runs.transcriptMax` to `2GiB`
- **THEN** the run's timeout has source `actor`, its transcript limit is 2147483648 bytes with source `theatre`,
  and its start timeout is the default with source `default`

#### Scenario: Nothing set
- **WHEN** no layer sets any run limit
- **THEN** every limit equals troupe's built-in default, with source `default`

### Requirement: The settable run limits and their forms
The `runs` group SHALL take `timeout`, `startTimeout`, `silenceAnnounce` and `cancelGrace` as durations (such as
`90s`, `1h30m`, `2d`) longer than zero; `transcriptMax` and `stderrMax` as sizes (a whole number and `B`, `KiB`,
`MiB` or `GiB`) larger than zero; and `failFastOnAuthRetry` as a boolean. It SHALL take no other field.

#### Scenario: A size in binary units
- **WHEN** an actor sets `runs.stderrMax` to `4MiB`
- **THEN** its runs keep up to 4194304 bytes of standard error

#### Scenario: Turning fail-fast off
- **WHEN** an actor sets `runs.failFastOnAuthRetry` to false and its runner reports a retry with reason
  `authentication`
- **THEN** the run isn't cancelled for it

### Requirement: The cancel grace has a floor
The cancel grace SHALL be at least 10 seconds, at every layer, because each runner's own stop of its engine assumes
that much. A lower value SHALL be refused as malformed, naming the floor.

#### Scenario: A grace below the floor
- **WHEN** a person runs `troupe config set actors.coder.runs.cancelGrace=5s`
- **THEN** it's refused, naming `actors.coder.runs.cancelGrace` and that the floor is 10s
- **AND** nothing is recorded

#### Scenario: A longer grace
- **WHEN** the theatre sets `runs.cancelGrace` to `30s` and a run is cancelled
- **THEN** the runner has 30 seconds to exit before its process tree is killed

### Requirement: A malformed run limit is refused, never a fall-through
A run limit that's present but malformed, at any layer, SHALL be refused with an error naming where it is set (the
config path, the variable or `--timeout`), what's valid and the fix. It SHALL NOT fall through to the next layer.
Config SHALL refuse it when it's set; perform SHALL refuse it before anything is recorded.

#### Scenario: A bad duration in config
- **WHEN** a person runs `troupe config set actors.coder.runs.timeout=3hours`
- **THEN** it's refused, naming `actors.coder.runs.timeout` and the duration form, such as `90s`, `10m`, `1h30m`
- **AND** nothing is recorded

#### Scenario: An unknown field
- **WHEN** a person runs `troupe config set --json 'theatre.runs.maxTimeout="2h"'`
- **THEN** it's refused as a field `runs` doesn't take, listing the fields it does

#### Scenario: A decimal size unit
- **WHEN** a person sets `runs.transcriptMax` to `500MB`
- **THEN** it's refused, and the fix names the binary units, such as `500MiB`

#### Scenario: A hand-edited malformed limit reaches perform
- **WHEN** an actor's file holds `runs: {timeout: soon}` that config hasn't refused, and the actor is performed
- **THEN** perform fails before anything is recorded, naming `actors.<name>.runs.timeout` and the duration form

#### Scenario: Rehearsal refuses the same
- **WHEN** the same actor is performed with `--rehearse`
- **THEN** the rehearsal fails with the same error

### Requirement: Policy caps every run limit
Policy SHALL be able to cap each duration and size run limit, and require failing fast on authentication retries,
from the environment. A value a person sets beyond policy, at any layer, SHALL be refused with
`policy.limit-exceeded`, naming the layer, the value, the ceiling and its variable, before anything is recorded,
and never clamped. A default beyond it SHALL take the ceiling, with source `policy`.

#### Scenario: Policy's variables
- **WHEN** a person reads what caps the run limits
- **THEN** they're `TROUPE_POLICY_MAX_RUN_TIMEOUT`, `TROUPE_POLICY_MAX_START_TIMEOUT`,
  `TROUPE_POLICY_MAX_SILENCE_ANNOUNCE`, `TROUPE_POLICY_MAX_CANCEL_GRACE`, `TROUPE_POLICY_MAX_TRANSCRIPT`,
  `TROUPE_POLICY_MAX_STDERR` and `TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY`, each in its `runs` field's form

#### Scenario: A theatre value above the ceiling
- **WHEN** `TROUPE_POLICY_MAX_RUN_TIMEOUT` is `2h` and the theatre sets `runs.timeout` to `3h`
- **THEN** perform fails with `policy.limit-exceeded`, naming `theatre.runs.timeout`, `3h` and the ceiling `2h`

#### Scenario: A flag above the ceiling
- **WHEN** `TROUPE_POLICY_MAX_RUN_TIMEOUT` is `2h` and a person runs `troupe perform coder --timeout 3h`
- **THEN** perform fails with `policy.limit-exceeded`, naming `--timeout`, `3h`, the ceiling `2h` and
  `TROUPE_POLICY_MAX_RUN_TIMEOUT`
- **AND** nothing is recorded

#### Scenario: A default above the ceiling
- **WHEN** `TROUPE_POLICY_MAX_RUN_TIMEOUT` is `30m` and no layer sets `runs.timeout`
- **THEN** the run's timeout is 1800 seconds, with source `policy`

#### Scenario: A malformed ceiling
- **WHEN** `TROUPE_POLICY_MAX_TRANSCRIPT` is `2GB` and an actor is performed
- **THEN** perform fails with `policy.invalid-value`, naming `TROUPE_POLICY_MAX_TRANSCRIPT`

#### Scenario: Policy requires failing fast
- **WHEN** `TROUPE_POLICY_REQUIRE_FAIL_FAST_ON_AUTH_RETRY` is `true` and an actor sets
  `runs.failFastOnAuthRetry` to false
- **THEN** perform fails with `policy.limit-exceeded`, naming the actor's field and the policy variable

### Requirement: A run records every limit's value and source when it starts
An actor's run SHALL record, with its start and again with its end, every limit it runs under, by name: its value
in seconds or bytes, its source (`flag`, `step`, `actor`, `theatre`, `env`, `policy` or `default`), and, where the
environment set it and a nearer layer won, the environment's value. Limits troupe doesn't let users set SHALL be
recorded with source `default`.

#### Scenario: An overridden environment value is recorded
- **WHEN** `TROUPE_SETTING_RUN_TIMEOUT` is `30m` and the actor sets `runs.timeout` to `2h`
- **THEN** the run's start records `run_timeout` as value 7200, source `actor`, and env 1800

#### Scenario: Every limit is recorded
- **WHEN** an actor's run starts with no limit set anywhere
- **THEN** its start records all nine limits, each with source `default`

### Requirement: A paused run's later parts keep the limits its start recorded
A run that pauses and is carried on SHALL run each later part under the limits its start recorded, its run timeout
less the time its earlier parts ran, whatever config or the environment's settings say when it's carried on.

#### Scenario: The environment changed while a run waits
- **WHEN** a run started with `TROUPE_SETTING_RUN_TIMEOUT` at `2h` pauses, the environment's
  `TROUPE_SETTING_RUN_TIMEOUT` is `10m` when the run is resumed
- **THEN** the resumed part's timeout is two hours less the time the first part ran

#### Scenario: A run paused before limits were recorded
- **WHEN** a run whose start recorded no limits, because it started before runs recorded them, is resumed
- **THEN** resume refuses with `run.cannot-carry-on`, its `missing` is `["limits"]`, and its fix is to discard the
  performance and perform it again

### Requirement: Policy's ceilings hold a paused run's recorded limits
Policy's ceilings as they are when a paused run is carried on SHALL hold each limit its start recorded as they hold a
start's: a recorded value a person set beyond one SHALL refuse the resume with `policy.limit-exceeded` before
anything is recorded, and a recorded value no layer set SHALL take the ceiling, with source `policy`.

#### Scenario: A ceiling lowered while a run waits caps a default
- **WHEN** a run started with the default run timeout pauses, and `TROUPE_POLICY_MAX_RUN_TIMEOUT` is below it when
  the run is resumed
- **THEN** the resumed part's timeout is the ceiling less the time the first part ran, with source `policy`

#### Scenario: A ceiling lowered while a run waits refuses a value set
- **WHEN** a run started with `TROUPE_SETTING_RUN_TIMEOUT` at `2h` pauses, and `TROUPE_POLICY_MAX_RUN_TIMEOUT` is
  `1h` when the run is resumed
- **THEN** resume refuses with `policy.limit-exceeded`, naming `TROUPE_SETTING_RUN_TIMEOUT` and the ceiling, whose
  fix is to raise the ceiling or discard the performance, and nothing is recorded

### Requirement: A limit's error says how to change it
When a run ends because of its run timeout, its transcript limit or its start timeout, the error SHALL name the
limit's value and source, and its fix SHALL name how a person changes it (the config path that set it or would set
it, the environment variable, and for the run timeout `--timeout`), never an internal constant.

#### Scenario: The default timeout runs out
- **WHEN** a run is still going after the default hour
- **THEN** it ends `timed-out` with `run.timeout`, whose details give the limit, source `default`, and whose fix
  names `actors.<name>.runs.timeout`, `theatre.runs.timeout` and `--timeout`
- **AND** the error doesn't mention `RUN_TIMEOUT_SECONDS`

#### Scenario: A theatre-set transcript limit is passed
- **WHEN** a run passes a transcript limit the theatre set
- **THEN** it fails with `run.transcript-too-large`, whose fix names `theatre.runs.transcriptMax` and the actor's
  `runs.transcriptMax`

### Requirement: Perform's timeout is a parameter of the command
`troupe perform --timeout <duration>` SHALL set the run timeout of every actor run the performance starts, as the
nearest layer, with source `flag`. It SHALL be passed to the core as given and checked there. A value that isn't a
duration longer than zero SHALL fail with `performance.timeout-refused`, naming `--timeout` and the duration form,
before anything is recorded.

#### Scenario: A longer run
- **WHEN** a person runs `troupe perform coder --timeout 3h`
- **THEN** coder's run is cancelled as timed out only after three hours, and records its run timeout with source
  `flag`

#### Scenario: A timeout that isn't a duration
- **WHEN** a person runs `troupe perform coder --timeout 3hours`
- **THEN** it fails with `performance.timeout-refused`, naming `--timeout` and the duration form, such as `90s`,
  `10m`, `1h30m`
- **AND** no performance and no run is recorded

#### Scenario: Rehearsing with a timeout
- **WHEN** a person runs `troupe perform coder --timeout 0s --rehearse`
- **THEN** the rehearsal fails with `performance.timeout-refused`

#### Scenario: A flow whose first step is a tool
- **WHEN** a person runs `troupe perform release --timeout 3h`, release's first step is a `wait` and its second is
  the actor coder, and the performance is resumed once the wait is due
- **THEN** the performance's start records the timeout, and coder's run records its run timeout as 10800 seconds
  with source `flag`
