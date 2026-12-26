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

### Requirement: Status names the holders of each waiting item's role
`troupe status` without a run SHALL follow the role of each open question and open cue with its holders, as the
people spec defines them: `(held by sam)`, or `(held by you, sam)` when the reader holds it, `you` first and
then the other holders in handle order. When nobody holds the role it SHALL say `(nobody holds <role>)`. With no
people configured, an item for `director` SHALL be shown as before, with nothing after its role, and an item for any
other role SHALL say nobody holds it.

#### Scenario: Another person's question
- **WHEN** ada holds `director`, a flow asks `director` "Keep the v1 flag?", and sam runs `troupe status`
- **THEN** it lists `01JD9  review  step confirm asks director (held by ada): "Keep the v1 flag?"`

#### Scenario: A question you hold with someone else
- **WHEN** ada and sam hold `qa`, a flow asks `qa` "Ship 2.1?", and sam runs `troupe status`
- **THEN** its line reads `asks qa (held by you, ada): "Ship 2.1?"`

#### Scenario: A role nobody holds
- **WHEN** people are configured, nobody holds `qa`, and a flow asks `qa`
- **THEN** its line reads `asks qa (nobody holds qa): ...`

#### Scenario: An open cue's holders
- **WHEN** sam holds `director`, and the flow `review`'s landing conflicts in `NOTES.md`
- **THEN** its line reads `review  waiting for director (held by sam): the landing conflicts in NOTES.md`

#### Scenario: No people configured
- **WHEN** config declares no people, a flow asks `director`, and another asks `qa`
- **THEN** the first line reads `asks director: ...` as before, and the second `asks qa (nobody holds qa): ...`

### Requirement: Status lists what's yours first, and marks it
The open questions and cues for roles the reader holds SHALL be listed first: their questions, then their cues, then
the other questions, then the other cues, each group newest first. When the reader holds the role as a person config lists, each SHALL start with `→ ` and every other open question's and
cue's line with two spaces. Nothing SHALL be left out because it isn't the reader's. With no people configured,
nothing SHALL be marked.

#### Scenario: The issue's example
- **WHEN** sam holds `qa` and ada holds `director`, flow release asks `qa` "Ship 2.1?" at its step `sign-off`, flow review
  asks `director` "Keep the v1 flag?" at its step `confirm`, and sam runs `troupe status`
- **THEN** it lists `→ 01JD6  release  step sign-off asks qa (held by you): "Ship 2.1?"`, then
  `  01JD9  review  step confirm asks director (held by ada): "Keep the v1 flag?"`

#### Scenario: Nothing yours
- **WHEN** people are configured, the reader maps to no person, and a flow asks `director`
- **THEN** the question is listed, unmarked

#### Scenario: No people configured
- **WHEN** config declares no people, and a flow asks `director`
- **THEN** its line starts with the performance, with no mark

### Requirement: Status --mine lists only what's yours
`troupe status --mine` SHALL list only the open questions and cues for roles the reader holds, in the order and with
the marks status gives them, and no runs. When none is open it SHALL print `Nothing waits for you.` `--mine` SHALL
NOT be given with a run or with `--limit`: the request is refused as invalid, saying that `--mine` lists what waits
for you, not runs.

#### Scenario: Only yours
- **WHEN** sam holds `qa`, a flow asks `qa` and another asks `director`, which ada holds, and sam runs
  `troupe status --mine`
- **THEN** it lists the question for `qa` alone, and no runs

#### Scenario: Nothing waits for you
- **WHEN** nothing open is for a role sam holds, and sam runs `troupe status --mine`
- **THEN** it prints `Nothing waits for you.` and exits 0

#### Scenario: No people configured
- **WHEN** config declares no people, a flow asks `director` and another asks `qa`, and a person runs
  `troupe status --mine`
- **THEN** it lists the question for `director` alone

#### Scenario: With a run
- **WHEN** a person runs `troupe status 01JD6 --mine`
- **THEN** it is refused as an invalid request, and nothing is listed

### Requirement: Status's JSON says who holds each waiting item's role
In `troupe status --json`, each open question and each open cue SHALL hold `holders`, the handles of its role's
holders in handle order (empty when nobody holds it, and with no people configured), and `yours`, whether the reader
holds its role. The result SHALL hold `you`, the handle of the person the reader's identity maps to, only when it maps
to one.

#### Scenario: Holders and yours
- **WHEN** sam lists `sam@example.com` and holds `qa`, a flow asks `qa`, and sam runs `troupe status --json`
- **THEN** the question holds `holders: ["sam"]` and `yours: true`, and the result holds `you: "sam"`

#### Scenario: No people configured
- **WHEN** config declares no people, a flow asks `director`, and a person runs `troupe status --json`
- **THEN** the question holds `holders: []` and `yours: true`, and the result holds no `you`

### Requirement: Status lists everything when it can't tell who's reading
When troupe can't tell who the reader is, status SHALL still list every open question and cue. Once people are
configured, nothing SHALL be theirs; with no people configured, items for `director` SHALL still be theirs, as before.

#### Scenario: Nobody can be identified
- **WHEN** people are configured, the identity chain resolves nobody, and a person runs `troupe status --json`
- **THEN** it lists every open question and cue, each with `yours: false`, and no `you`

#### Scenario: Nobody can be identified, with no people configured
- **WHEN** config declares no people, the identity chain resolves nobody, a flow asks `director`, and a person runs
  `troupe status`
- **THEN** its line reads `asks director: ...` as before, and its JSON holds `yours: true`

### Requirement: Troupe question names the holders of the role it's for
`troupe question` SHALL follow the role it's for, and where that came from, with its holders as status names them:
`For: qa (the actor's questions.to); held by you, sam`, or `; nobody holds qa`. With no people configured, a question
for `director` SHALL be shown as before. Its `--json` result SHALL hold `holders` and `yours`, and `you` as status's
does.

#### Scenario: A question someone else holds
- **WHEN** sam holds `qa`, a flow's step asks `qa`, and ada runs `troupe question 01JD6`
- **THEN** it shows `For: qa (the step's with.to); held by sam`

#### Scenario: No people configured
- **WHEN** config declares no people, and a flow asks `director` by default
- **THEN** `troupe question` shows `For: director (default)`, as before

### Requirement: Status and logs show each step's exit and where it went
`troupe status <performance>` and `troupe logs <performance>` SHALL show, for each step's run that took an exit, the
exit, its reason when it has one, and where it went: the step after it, or the end it reached. A performance that
ended at an exit SHALL say so with its outcome, and one ended `failed`, `timed-out` or `stopped` SHALL name
`troupe accept <performance>` and `troupe discard <performance>`. Status's JSON SHALL carry each run's exit and reason.

#### Scenario: A step that chose an exit
- **WHEN** `review`'s agent chose `amend` with reason "the intro repeats itself", and `rewrite` ran next
- **THEN** status shows `review` exited `amend` ("the intro repeats itself") on to `rewrite`

#### Scenario: A timed-out performance
- **WHEN** the step `write` exited `timeout` with nothing routed
- **THEN** status shows the performance `timed-out` at `write`, with its work held, naming `troupe accept
  <performance>` and `troupe discard <performance>`

#### Scenario: An exit that discarded
- **WHEN** `review` exited `reject`, routed to `discard`
- **THEN** status shows the performance `rejected` at `review`'s exit `reject`, with nothing to do

#### Scenario: A stopped performance
- **WHEN** the performance p3's step `review` exited `hold`, routed to `stop`
- **THEN** status reads `p3 stopped at step review (exit hold): troupe accept p3 or troupe discard p3`

### Requirement: Perform names the holders of the role it waits for
When `perform`, `answer` or `resume` stops at a question or at a landing conflict, its message SHALL name the role's
holders as status does: `waiting for an answer from qa (held by sam)`, and `the landing conflicts in NOTES.md, for
director (held by sam)`. Its result SHALL hold `waits`, the role it stopped for with its `holders` and `yours`, and
`you` as status's does. With no people configured, a stop for `director` SHALL be worded as before.

#### Scenario: Stopping at a question
- **WHEN** sam holds `qa`, and ada runs `troupe perform release`, whose step `sign-off` asks `qa`
- **THEN** standard output says `step sign-off (ask): waiting for an answer from qa (held by sam)`, and it exits 4

#### Scenario: Stopping at a landing conflict
- **WHEN** sam holds `director`, and ada performs a worktree actor whose changes conflict with ada's `NOTES.md`
- **THEN** perform says the landing conflicts in `NOTES.md`, for `director (held by sam)`, and it exits 4

#### Scenario: Nobody holds the role
- **WHEN** people are configured, nobody holds `qa`, and a flow stops at a question for `qa`
- **THEN** perform says `waiting for an answer from qa (nobody holds qa)`

#### Scenario: No people configured
- **WHEN** config declares no people, and a flow stops at a question for `director`
- **THEN** perform says `waiting for an answer from director`, as before

### Requirement: Status and logs follow a human actor with its person
Wherever `troupe status <run>` and `troupe logs <run>` show a human actor (who started the run, who settled its
landing conflict, who answered its question, who resumed it), they SHALL follow its ID with the person its lineage
records: `ada@personal.dev (person ada)`, or `bob@example.com (no person)` for `none`. An actor whose lineage records
no person SHALL be shown by its ID alone, as before.

#### Scenario: Who started a run
- **WHEN** `ada` lists `ada@personal.dev`, a person with that git `user.email` performs an actor, and runs
  `troupe status <run>`
- **THEN** it shows `started by: ada@personal.dev (person ada)`

#### Scenario: A landing conflict settled by an unmatched identity
- **WHEN** people are configured, nobody lists `bob@example.com`, and bob accepts a performance whose landing
  conflicted
- **THEN** `troupe status <run>` shows the landing accepted by `bob@example.com (no person)`

#### Scenario: A question's answer in the logs
- **WHEN** `sam` lists `sam@example.com`, and a person with that identity answers a flow's question
- **THEN** `troupe logs <run>` shows the answer by `sam@example.com (person sam)`

#### Scenario: No people configured
- **WHEN** config declares no people, and ada accepts a performance whose landing conflicted
- **THEN** `troupe status <run>` shows the landing accepted by `ada@example.com`, with nothing after it

#### Scenario: troupe acting by itself
- **WHEN** troupe lands a run's changes cleanly on the host `build-01`
- **THEN** status shows the landing by `core@build-01`, `clean`, with nothing after it

### Requirement: A role's step's exit names its agent and the role
For a step whose performer was a role, when its agent chose the exit, `troupe status <performance>` and
`troupe logs <performance>` SHALL name the agent and the role after the exit and its reason:
`exit: approve ("reads well") by claude-editor, as editor, to land`. An exit troupe took (`failed`, `timeout`) and
an actor's step's exit SHALL read as they do without roles. Status's JSON SHALL carry, on each run's exit, who took
it and the role, when its step's performer was a role.

#### Scenario: An agent's role chooses an exit
- **WHEN** at the step `review` (performer `editor`, held by `claude-editor`) the agent chose `approve` with the reason
  "reads well", routed to `land`
- **THEN** status and logs show `exit: approve ("reads well") by claude-editor, as editor, to land`

#### Scenario: troupe takes the exit at a role's step
- **WHEN** the run at the role step `review` timed out, with `timeout` unrouted
- **THEN** status shows `exit: timeout, ending the performance timed-out`, as for any step

### Requirement: Status shows a waiting person step in three lines
`troupe status` without a run SHALL list a performance waiting at a person step with the questions and cues, by the
same rules for the reader's own first and marked: a line naming the performance, its flow, the step, its role and the
role's holders; a line saying where to work, the worktree's path and its branch, or a branch of the reader's own from it
(`git switch -c <step> <branch>`); and a line with the `troupe
done` command and the step's exits.

#### Scenario: A step you hold
- **WHEN** sam and ada hold `editor`, a performance waits at `review` with exits `approve` and `amend`, and sam runs
  `troupe status`
- **THEN** it lists, first and marked `→ `, the performance's id, `publish`, `step review waits for you to do it, as
  editor (held by you, ada)`, the worktree's path and `git switch -c review troupe/<performance>/review-1`, and `troupe done
  <performance> --exit approve|amend --message "…"` with `[--commit <commit or branch>]`

### Requirement: Status shows a person step's deadline
`troupe status` SHALL show a waiting person step's deadline when it has one, and once it has passed, that `troupe
resume` takes the step's `timeout` exit and where that exit goes.

#### Scenario: An overdue step
- **WHEN** `review`'s deadline passed at 10:00 and its `timeout` routes to `write`
- **THEN** its lines say it's been overdue since 10:00, and that `troupe resume <performance>` takes its `timeout` exit
  to `write`

### Requirement: Status of a performance at a person step shows its direction and briefs
`troupe status <performance>` waiting at a person step SHALL show the three lines, the step's direction, and the
earlier steps' briefs, and say they're also in the worktree's `.troupe/performance/`.

#### Scenario: What to do
- **WHEN** `review`'s direction is "Check the post reads well", `write` ran before it, and sam runs `troupe status
  <performance>`
- **THEN** it shows the three lines, "Check the post reads well", and `write`'s brief, and names the worktree's
  `.troupe/performance/`

### Requirement: Logs show a person step's start and done
`troupe logs` SHALL show a person step's run as waiting for someone who holds its role, on its branch, then, once done,
who did it, as which role and whether they hold it, the exit and its message, and the commit, or that nothing changed.

#### Scenario: A done step
- **WHEN** sam did `review` with `--commit 4e1f2a7 --exit approve --message "Reads well"`
- **THEN** its logs show it waited for `editor` on `troupe/<performance>/review-1`, then `done by sam, as editor (holds
  it): exit approve ("Reads well"), commit 4e1f2a7`
