# status-and-logs Specification

## Purpose

Capability: `cap:cli`, `cap:runs`

`troupe status` and `troupe logs`: listing runs and showing one, as text or JSON, with its audit, its recorded notices,
its tokens and cost to four decimal places, and each actor by its current name.

## Requirements

### Requirement: Status and logs commands
`troupe status [<ref>] [--limit <n>]` SHALL show performances and runs, and `troupe logs <ref> [--follow]` SHALL show
a run's log, each as the `status` and `logs` queries return them, where `<ref>` names a run or a performance. Each
line of the list SHALL start with the performance's id. Both SHALL show the store's notices, and the notices the query
derives when it reads a run, on standard error. The notices a run recorded are part of its history, shown as its
summary and log are.

#### Scenario: Logs from another terminal
- **WHEN** a person runs `troupe logs <run> --follow` in another terminal while the run is going
- **THEN** each event appears as it is recorded, and the command exits 0 when the run's end is recorded

#### Scenario: A derived notice stays on standard error
- **WHEN** a person runs `troupe logs <run>` for an `interrupted` run that recorded a `run.silent` notice
- **THEN** the `run.silent` notice is on standard output, among the events, and `run.interrupted` is on standard
  error

### Requirement: Query results as JSON
`troupe status` and `troupe logs` SHALL take `--json`, which writes the query's result to standard output exactly in
its protocol shape. With `--follow`, each update SHALL be written as one line, then the result.

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json`
- **THEN** standard output is one JSON document that validates against the `status` result schema

### Requirement: Status and logs show a run's audit
`troupe status <run>` SHALL show a run's audit beside its outcome: each change outside the declaration, with its
path, what happened to it and the effect it needed; that every change was declared, when none was outside; or that
the audit couldn't run, with its error. `troupe logs <run>` SHALL show the same after the run's outcome. A run with no
audit recorded SHALL show no audit line.

#### Scenario: Status of a timed-out run that changed a file outside its declaration
- **WHEN** a person runs `troupe status <run>` for a run that timed out after writing `notes.md`, which its actor
  doesn't declare
- **THEN** the output shows outcome `timed-out`, and that `notes.md` was added outside the declaration and needed
  `write`

#### Scenario: Logs of a cancelled run that changed a file outside its declaration
- **WHEN** a person runs `troupe logs <run>` for a cancelled run that removed `README.md`, which its actor doesn't
  declare deleting
- **THEN** after the events, the output shows the run's outcome `cancelled`, and that `README.md` was removed outside
  the declaration and needed `delete`

#### Scenario: Status of a failed run that stayed inside its declaration
- **WHEN** a person runs `troupe status <run>` for a failed run whose every change was declared
- **THEN** the output says every change the run made was declared

#### Scenario: Status of a run in the theatre that changed a file outside its declaration
- **WHEN** a person runs `troupe status <run>` for a failed run in the theatre whose audit names `notes.md`
- **THEN** the output also says a run in the theatre counts every change made there while it ran, by anyone

#### Scenario: Status of a run with no audit
- **WHEN** a person runs `troupe status <run>` for a run whose runner never started
- **THEN** the output has no audit line

### Requirement: Status and logs show a run's recorded notices
`troupe status <run>` SHALL list each notice the run recorded, with the time it was recorded, its code and its
problem. `troupe status` SHALL add a run's notice count to its line when it recorded any. `troupe logs <run>` SHALL
show each recorded notice on standard output, on its own line among the run's events in recorded order, marked as a
notice. A run that recorded no notice SHALL show no notice line.

#### Scenario: Status of a run that fell silent
- **WHEN** a person runs `troupe status <run>` for a run that recorded a `run.silent` notice
- **THEN** the output lists the notice with its time, the code `run.silent` and its problem

#### Scenario: The list of runs
- **WHEN** a person runs `troupe status` and one listed run recorded two notices
- **THEN** that run's line says it has 2 notices, and the other runs' lines say nothing about notices

#### Scenario: Logs of a run that retried
- **WHEN** a person runs `troupe logs <run>` for a run that sent `init`, a `retry` event and a result
- **THEN** standard output shows the `init` line, the `retry` line, a notice line for `run.retrying`, then the result
  line

#### Scenario: Following a run that falls silent
- **WHEN** a person runs `troupe logs <run> --follow` while the run falls silent
- **THEN** the `run.silent` notice line appears on standard output once it is recorded, among the event lines

#### Scenario: A run with no notices
- **WHEN** a person runs `troupe status <run>` for a run that recorded no notice
- **THEN** the output has no notice line

### Requirement: Status shows a run's tokens and cost
`troupe status <run>` SHALL show, after the run's event count, a `tokens:` line naming each token counter the run's
summary carries, and a `cost:` line with the amount and its kind: `reported by the service`, or, with `~` before the
amount, `estimated from the runtime's price`. A run whose summary has no `usage` SHALL show no `tokens:` line, and one
with no `cost` no `cost:` line.

#### Scenario: A run whose service reported its cost
- **WHEN** a person runs `troupe status <run>` for a run whose summary has `usage` of 1204 input, 9817 output, 182330
  cache-read and 14022 cache-write tokens, and `cost` 0.4213 `reported`
- **THEN** after `events:` the output shows
  `tokens: 1,204 input, 9,817 output, 182,330 cache read, 14,022 cache write` and
  `cost: $0.4213, reported by the service`

#### Scenario: A run whose cost was estimated
- **WHEN** a person runs `troupe status <run>` for a run whose summary has `usage` of 3410 input, 2066 output, 21504
  cache-read and 0 cache-write tokens, and `cost` 0.0136 `estimated`
- **THEN** the output shows `tokens: 3,410 input, 2,066 output, 21,504 cache read, 0 cache write` and
  `cost: ~$0.0136, estimated from the runtime's price`

#### Scenario: A run whose runner reported neither
- **WHEN** a person runs `troupe status <run>` for an Ollama run whose summary has no `usage` and no `cost`
- **THEN** the output has no `tokens:` line and no `cost:` line

#### Scenario: Tokens but no price
- **WHEN** a person runs `troupe status <run>` for an OpenAI run with no price, whose summary has `usage` and no `cost`
- **THEN** the output shows the `tokens:` line and no `cost:` line

#### Scenario: A counter the runner left out
- **WHEN** a person runs `troupe status <run>` for a run whose `usage` has no `cacheWriteTokens`
- **THEN** the `tokens:` line names input, output and cache read only, and never shows 0 cache write

### Requirement: The list of runs shows each run's cost
`troupe status` SHALL end a run's line with its cost when its summary carries one: the amount for a reported cost,
and `~` before the amount and `estimated` after it for an estimate. A run with no `cost` SHALL show none on its
line, and the list SHALL show no token counts.

#### Scenario: Runs with a reported cost, an estimate and neither
- **WHEN** a person runs `troupe status` and the listed runs are one with 42 events and a reported cost of 0.4213,
  one with 17 events and an estimated cost of 0.0136, and one with 17 events and no cost
- **THEN** the first line ends `42 events, $0.4213`, the second ends `17 events, ~$0.0136 estimated`, and the third
  ends `17 events`

#### Scenario: A run with notices and a cost
- **WHEN** a person runs `troupe status` and a listed run recorded 2 notices and reported a cost of 0.4213
- **THEN** its line ends `2 notices, $0.4213`

### Requirement: Logs show a run's tokens and cost on its result
Wherever troupe shows a run's `result` event as a line (`troupe logs`, with or without `--follow`, and `perform`'s
event lines), the line SHALL end with the tokens and cost the result carries, in brackets, an estimate marked with
`~` and `estimated` and a reported cost with `reported`. A result with neither SHALL show no brackets; one with only
one of them SHALL show only that one.

#### Scenario: A result with a reported cost
- **WHEN** a person runs `troupe logs <run>` for a run whose result is ok, with message `All 18 tests pass.`, the
  four counters 1204, 9817, 182330 and 14022, and `costUsd` 0.4213
- **THEN** the result line ends `result: ok: All 18 tests pass. (tokens 1,204 in, 9,817 out, 182,330 cache read,
  14,022 cache write; cost $0.4213, reported)`

#### Scenario: A result with an estimated cost
- **WHEN** a person runs `troupe logs <run>` for a run whose result is ok, with message `Reviewed 3 files.`, the
  counters 3410, 2066, 21504 and 0, and `estimatedCostUsd` 0.0136
- **THEN** the result line ends `result: ok: Reviewed 3 files. (tokens 3,410 in, 2,066 out, 21,504 cache read,
  0 cache write; cost ~$0.0136, estimated)`

#### Scenario: A result with neither
- **WHEN** a person runs `troupe logs <run>` for a run whose result carried no usage and no cost
- **THEN** the result line ends with the result's message, with nothing after it

#### Scenario: A result with tokens and no cost
- **WHEN** a person runs `troupe logs <run>` for a run whose result carried usage and no cost
- **THEN** the result line ends with the tokens in brackets and no cost

#### Scenario: The footer doesn't repeat them
- **WHEN** a person runs `troupe logs <run>` for a run whose result carried usage and a cost
- **THEN** the `run <id>: <outcome>` line after the events shows neither

### Requirement: A cost is shown to four decimal places, never as a false zero
troupe SHALL show a cost in US dollars to four decimal places. A non-zero cost that would show as `$0.0000` SHALL be
shown as `under $0.0001`, and an estimate as `~under $0.0001`. A cost reported or estimated as exactly 0 SHALL be
shown as `$0`. Token counts SHALL be shown with a comma between each group of three digits.

#### Scenario: A tiny estimate
- **WHEN** a person runs `troupe status <run>` for a run whose `cost` is 0.00003 `estimated`
- **THEN** the output shows `cost: ~under $0.0001, estimated from the runtime's price`

#### Scenario: A cost of exactly zero
- **WHEN** a person runs `troupe status <run>` for a run whose `cost` is 0 `reported`
- **THEN** the output shows `cost: $0, reported by the service`

#### Scenario: Rounding
- **WHEN** a person runs `troupe status <run>` for a run whose `cost` is 0.123456 `reported`
- **THEN** the output shows `cost: $0.1235, reported by the service`

### Requirement: Status and logs show an actor's current name
When a run's actor has been renamed since the run, `troupe status` and `troupe logs` SHALL show the name it ran under
followed by its current name, as `tester (now qa)`, following a chain of renames to the current name: status in the
run's actor column or line, and logs in an `actor:` line after the run's outcome. A run's recorded actor SHALL NOT
change.

#### Scenario: A run before a rename
- **WHEN** a run of `tester` is recorded, then `tester` is renamed `qa`, and a person runs `troupe status`
- **THEN** the run's line shows `tester (now qa)`

#### Scenario: A chain of renames
- **WHEN** a run of `tester` is recorded, then `tester` is renamed `qa` and `qa` renamed `checker`, and a person runs
  `troupe logs` on the run
- **THEN** it shows `actor: tester (now checker)`

#### Scenario: An actor that wasn't renamed
- **WHEN** a run's actor has its name still
- **THEN** status shows the name alone, and logs adds no `actor:` line

#### Scenario: An actor removed since
- **WHEN** a run's actor has been removed since, with no rename
- **THEN** status shows the name alone, and logs adds no `actor:` line

### Requirement: Status and logs name the person beside a human actor
Wherever `troupe status <run>` and `troupe logs <run>` show a human actor (who started the run, who answered or
approved at its gate, who answered its question, who resumed it), they SHALL follow its ID with the person its lineage
records: `ada@personal.dev (person ada)`, or `bob@example.com (no person)` for `none`. An actor whose lineage records
no person SHALL be shown by its ID alone, as before.

#### Scenario: Who started a run
- **WHEN** `ada` lists `ada@personal.dev`, a person with that git `user.email` performs an actor, and runs
  `troupe status <run>`
- **THEN** it shows `started by: ada@personal.dev (person ada)`

#### Scenario: An answer at a gate by an unmatched identity
- **WHEN** people are configured, nobody lists `bob@example.com`, and bob approves a run's cue
- **THEN** `troupe status <run>` shows the gate's step as approved by `bob@example.com (no person)`

#### Scenario: A question's answer in the logs
- **WHEN** `sam` lists `sam@example.com`, and a person with that identity answers a flow's question
- **THEN** `troupe logs <run>` shows the answer by `sam@example.com (person sam)`

#### Scenario: No people configured
- **WHEN** config declares no people, and ada approves a run's cue
- **THEN** `troupe status <run>` shows the step approved by `ada@example.com`, with nothing after it

#### Scenario: troupe acting by itself
- **WHEN** troupe approves a run's changes at a gate on the host `build-01`
- **THEN** status shows the step approved by `core@build-01`, with nothing after it
