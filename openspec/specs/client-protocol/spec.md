# client-protocol Specification

## Purpose

Capability: `cap:core-api`, `cap:protocol`

Defines the commands and queries every surface uses to reach troupe's core: language-neutral messages that the CLI
calls in process today and a run server will serve later, so no behaviour exists in only one surface.

## Requirements

### Requirement: Commands and queries are JSON Schema in the protocol
Every command and query a surface can call SHALL be defined as JSON Schema in `protocol/`: its request, its result
and, when it streams, its updates. troupe's own message types SHALL be checked against those schemas, so the two
can't drift.

#### Scenario: Messages validate against their schemas
- **WHEN** any request, update or result that troupe builds or accepts for `perform`, `status`, `logs`,
  `config-set`, `config-get` or `sync` is serialised
- **THEN** it validates against that message's schema in `protocol/`

#### Scenario: Generated messages agree with the types
- **WHEN** messages generated at random from the schemas are parsed by troupe and serialised again
- **THEN** each is accepted, and comes back unchanged

### Requirement: Surfaces reach the core only through the protocol's messages
A surface SHALL call the core by sending a request as data and receiving updates and a result as data. The CLI SHALL
reach `perform`, `status`, `logs`, `config-set`, `config-get` and `sync` only this way, in process.

#### Scenario: The CLI goes through the messages
- **WHEN** the CLI runs `perform`, `status`, `logs`, `config set`, `config unset`, `config get` or `sync`
- **THEN** the core receives a request that validates against that method's request schema
- **AND** what the CLI shows is rendered from updates and a result that validate against their schemas

### Requirement: Requests are read strictly
A request with an unknown method, an unknown field, a missing field, a value of the wrong type, or a value outside
its pattern or range SHALL be refused, naming the method or field and what was wrong. Nothing in a request SHALL be
replaced by a default except an absent optional field.

#### Scenario: An unknown field
- **WHEN** a `status` request has a field its schema doesn't define
- **THEN** it is refused with `client.invalid-request`, naming the field

#### Scenario: An unknown method
- **WHEN** a surface calls a method the protocol doesn't define
- **THEN** it is refused with `client.unknown-method`, naming the method

### Requirement: A request can't widen what troupe does
A request SHALL NOT carry a host path, a command line, or a policy value. Paths in a request SHALL be relative to the
theatre, with `/`, and SHALL NOT leave it. The theatre, who is acting and policy SHALL come from the session the
surface establishes, never from the request.

#### Scenario: An absolute path in a request
- **WHEN** a `config-set` request sets an actor's `expect` to an absolute path, a drive, or a path containing `..`
- **THEN** it is refused, naming the path

#### Scenario: No way to name a program
- **WHEN** the `perform` and `config-set` requests are checked against their schemas
- **THEN** neither has a field that holds a command line or a program to run, and an actor's `runner` is a name from
  troupe's runner table, never a command

### Requirement: Long-running calls report progress as updates
A command or query that takes time SHALL send updates as things happen, before its result, so no surface waits
silently. Notices SHALL be sent as updates in the shared notice shape.

#### Scenario: Perform's updates
- **WHEN** a `perform` call runs
- **THEN** the surface receives a `started` update with the run id before any event update
- **AND** an update for each run event as it is recorded, in `seq` order
- **AND** an update for each notice, such as a silence or a retry

### Requirement: Failures are structured errors
A call that can't complete SHALL fail with an error in the protocol's error shape. A run that ends badly SHALL NOT be
a failed call: its outcome and error are part of `perform`'s result.

#### Scenario: A failed run is a result
- **WHEN** a `perform` call runs an actor whose run ends `failed`
- **THEN** the call returns a result whose run has outcome `failed` and the run's error

#### Scenario: A refused command is an error
- **WHEN** a `perform` call is refused before the run starts
- **THEN** the call fails with an error that validates against the protocol's error schema

### Requirement: A run summary carries what its state knows
A run summary SHALL carry `outcome` and `endedAt` exactly when its `state` is `ended`. It SHALL leave out `error`
when the outcome has none, `transcript` and `stderr` when the runner never started, `recording` when recording didn't
fail, `runner.reported` when the runner sent no init, and a worktree workspace's `clones` until its worktree is
made. An actor run's summary SHALL carry `workspace` always, and `changes` exactly when the workspace is a worktree.
No field of a summary SHALL be `null`.

#### Scenario: A running run
- **WHEN** `status` reports a run whose `perform` is still alive
- **THEN** its summary has state `running`, and no `outcome` or `endedAt`

#### Scenario: An ended run
- **WHEN** `status` reports a run whose end is recorded
- **THEN** its summary has state `ended`, an `outcome` and an `endedAt`

#### Scenario: A summary that contradicts its state
- **WHEN** a run summary has state `interrupted` and an `outcome`, or state `ended` and no `endedAt`
- **THEN** it doesn't validate against the client protocol's run schema

#### Scenario: A summary with a null
- **WHEN** a client reads a run summary in which any field is `null`
- **THEN** reading it fails, naming the field

#### Scenario: Changes that contradict the workspace
- **WHEN** a run summary has workspace `theatre` and `changes`, or changes `pending` and no diff reference
- **THEN** it doesn't validate against the client protocol's run schema

#### Scenario: A worktree not made yet
- **WHEN** `status` reports a worktree run whose start is recorded and whose worktree isn't made yet
- **THEN** its summary's workspace has its path, base and whether the theatre was dirty, and no `clones`
- **AND** the summary validates against the client protocol's run schema

#### Scenario: A tool's run
- **WHEN** `status` reports a wait step's run that has paused
- **THEN** its summary has state `waiting`, `tool` naming `wait` with its inputs, no `actor`, `runner` or
  `workspace`, and no `outcome`

### Requirement: A run summary names its transcript's format
A run summary SHALL carry `transcriptFormat` exactly when it carries `transcript`, as the run's end recorded it.

#### Scenario: A transcript and its format
- **WHEN** `status` reports an ended run whose runner started
- **THEN** its summary carries `transcript` and `transcriptFormat`, and a summary with one and not the other doesn't
  validate against the client protocol's run schema

### Requirement: Perform's request names an actor and a direction
A `perform` request SHALL hold the actor's name, an optional direction, an optional `rehearse` and optional `inputs`
(each input's name with its value as given: text, or a list of texts for a choice of several; spec:
step-references), and no runner, options or effect check.

#### Scenario: An interim field
- **WHEN** a `perform` request holds `runner`
- **THEN** it is refused with `client.invalid-request`, naming the field

#### Scenario: Inputs as given
- **WHEN** a `perform` request holds `inputs: {pr: "12"}` for the flow `release`
- **THEN** troupe parses `12` by `pr`'s declaration, as the CLI's `--input pr=12` would

### Requirement: Diff, accept and discard are protocol calls
`diff` SHALL be a query, and `accept` and `discard` commands, each defined in the client protocol with a request and
result schema. Each request SHALL name a run or a performance, and `accept` and `discard` requests SHALL take an
optional `reason` and `rehearse`, and no `override`. No request SHALL name a path, a diff or a workspace. The client
protocol SHALL define no approve or reject call.

#### Scenario: A request that names a diff
- **WHEN** an `accept` request holds a `diff` field
- **THEN** it is refused with `client.invalid-request`, naming the field

#### Scenario: Results validate
- **WHEN** a `diff`, `accept` or `discard` call succeeds or is refused
- **THEN** its result or error validates against the protocol's schema for that call

#### Scenario: No approve call
- **WHEN** a surface sends a request whose command is `approve` or `reject`
- **THEN** it is refused as a request the protocol doesn't define, and nothing is recorded

#### Scenario: An accept that names an override
- **WHEN** an `accept` request holds `override`
- **THEN** it is refused with `client.invalid-request`, naming the field

### Requirement: Init is a protocol command
`init` SHALL be a command in the client protocol, with a request and a result schema. Its request SHALL hold an
optional `audition` (with an optional `runner`) and an optional `rehearse`, and no path: the session says where the
theatre is made. The CLI SHALL reach `init` only through these messages, in process.

#### Scenario: A request that names a path
- **WHEN** an `init` request holds a `path` field
- **THEN** it is refused with `client.invalid-request`, naming the field

#### Scenario: Init's messages validate
- **WHEN** an `init` call succeeds, is rehearsed or is refused
- **THEN** its result or error validates against the protocol's schema for that call

#### Scenario: The CLI goes through the messages for init
- **WHEN** the CLI runs `troupe init --audition --runner scripted`
- **THEN** the core receives an `init` request that validates against its request schema
- **AND** what the CLI prints is rendered from a result that validates against the `init` result schema

### Requirement: Init's result carries its next steps as data
An `init` result for an audition SHALL list its next steps as data, in order: committing the theatre's directory,
allowing the local stage when the session's policy doesn't already, and performing the example flow with an example
direction. The perform step SHALL name the `troupe-run` extra its runner comes with, when it has one. Each surface SHALL
phrase the steps for its own users.

#### Scenario: The steps as data
- **WHEN** an `init` request with an audition succeeds in a session whose policy doesn't allow the local stage
- **THEN** its result's steps are a commit of `.troupe`, a local-stage allowance naming the policy setting, and a
  perform naming `review` and a direction, in that order

#### Scenario: Plain init has no steps to perform
- **WHEN** an `init` request with no audition succeeds
- **THEN** its result lists no perform step

#### Scenario: A runner in an extra
- **WHEN** an `init` request with an audition on the `example` runner, installed through its extra `example`, succeeds
- **THEN** its perform step's `extra` is `example`

#### Scenario: A runner in the base install
- **WHEN** an `init` request with an audition on the `scripted` runner succeeds
- **THEN** its perform step has no `extra`

### Requirement: A run summary carries its run's audit
A run summary SHALL carry `audit`, exactly as the run's end recorded it, exactly when the run has ended and its runner
started, that is when its state is `ended` and it carries a `transcript`. It SHALL leave `audit` out for a run that
hasn't ended and for one whose runner never started.

#### Scenario: A failed run's summary
- **WHEN** `status` reports a run that failed after changing `src/a.py` outside its declaration
- **THEN** its summary's `audit.outside` names `src/a.py`, what happened to it and the effect it needed

#### Scenario: A running run's summary
- **WHEN** `status` reports a run whose `perform` is still alive
- **THEN** its summary has no `audit`

#### Scenario: A summary whose audit has both findings and an error
- **WHEN** a run summary's `audit` has both `outside` and `error`
- **THEN** it doesn't validate against the client protocol's run schema

#### Scenario: A summary that leaves out its audit
- **WHEN** a run summary has state `ended` and a `transcript`, and no `audit`
- **THEN** it doesn't validate against the client protocol's run schema, and the SDK refuses to read it, naming
  `audit`

#### Scenario: An audit without a runner that started
- **WHEN** a run summary has state `ended`, no `transcript`, and an `audit`
- **THEN** it doesn't validate against the client protocol's run schema

### Requirement: A run summary carries its run's recorded notices
A run summary SHALL carry `notices`, each recorded notice of the run with the time it was recorded, in recorded
order, whatever the run's state. It SHALL leave `notices` out when the run recorded none, never sending it empty.

#### Scenario: A run that fell silent
- **WHEN** `status` reports a run that recorded one `run.silent` notice
- **THEN** its summary's `notices` holds one entry, with the time it was recorded and the notice's code, problem
  and fix
- **AND** the summary validates against the client protocol's run schema

#### Scenario: A run with no notices
- **WHEN** `status` reports a run that recorded no notice
- **THEN** its summary has no `notices`

#### Scenario: A summary with an empty notices list
- **WHEN** a run summary has `notices` as an empty list
- **THEN** it doesn't validate against the client protocol's run schema

### Requirement: A run summary carries its result's usage and cost
A run summary SHALL carry `usage` exactly as the run's recorded `result` event carries it, and `cost` with the result's
cost in US dollars as `usd` and its `kind`: `reported` for the result's `costUsd`, `estimated` for its
`estimatedCostUsd`. Each SHALL be left out when the result left it out, and both while no result is recorded.

#### Scenario: A run whose service reported its cost
- **WHEN** `status` reports a run whose result carried `usage` with all four counters and `costUsd` 0.4213
- **THEN** its summary's `usage` holds the same four counters, and its `cost` is `usd` 0.4213, `kind` `reported`

#### Scenario: A run whose cost was estimated
- **WHEN** `status` reports a run whose result carried `usage` and `estimatedCostUsd` 0.0136
- **THEN** its summary's `cost` is `usd` 0.0136, `kind` `estimated`

#### Scenario: A run whose runner reported neither
- **WHEN** `status` reports a run whose result carried no `usage` and no cost
- **THEN** its summary has no `usage` and no `cost`

#### Scenario: Tokens but no cost
- **WHEN** `status` reports a run whose result carried `usage` and no cost
- **THEN** its summary has `usage` and no `cost`

#### Scenario: A counter the runner left out
- **WHEN** `status` reports a run whose result's `usage` had `inputTokens` and `outputTokens` only
- **THEN** its summary's `usage` has those two counters and no cache counter

#### Scenario: A run with no result yet
- **WHEN** `status` reports a run whose `perform` is still alive and whose runner hasn't sent its result
- **THEN** its summary has no `usage` and no `cost`

#### Scenario: A cost of an unknown kind
- **WHEN** a run summary's `cost` has a `kind` other than `reported` or `estimated`, or lacks `usd` or `kind`
- **THEN** it doesn't validate against the client protocol's run schema, and reading it fails, naming `cost`

### Requirement: The logs result holds the run's log
The `logs` result SHALL hold `log`, the run's entries in recorded order. Each entry SHALL say its `kind`: `event`
for a run event, with its `seq`; `run-notice` for a recorded notice; `run-paused` for an actor's run's pause
mid-step, with its cue and call; `run-resumed` for its resume, with who, whether early and why. Only `event` has a
`seq`. Every entry SHALL name the run and when it was recorded. Following's updates SHALL carry the same entries.

#### Scenario: A log with a notice
- **WHEN** a client reads the `logs` result of a run that recorded a `run.retrying` notice after its `retry` event
- **THEN** its `log` holds an entry of kind `event` for the `retry` event, then one of kind `run-notice` holding
  the notice
- **AND** the result validates against the `logs` result schema

#### Scenario: A recorded notice while following
- **WHEN** a client follows a run that records a notice
- **THEN** it receives an update of kind `run-notice`, distinct from the `notice` updates `logs` itself sends

#### Scenario: A logged notice with a seq
- **WHEN** a `logs` result's entry has kind `run-notice` and a `seq`
- **THEN** it doesn't validate against the `logs` result schema

#### Scenario: A log with a mid-step pause
- **WHEN** a client reads the `logs` result of tester's run, which called `wait` as call `c7`, was resumed early and
  finished
- **THEN** its `log` holds the `tool_call` event and the paused `result`, then an entry of kind `run-paused` naming
  `c7`, `wait` and the cue, then one of kind `run-resumed` naming who resumed it and that it was early, then the
  resumed part's events
- **AND** the result validates against the `logs` result schema

### Requirement: A run summary's recording names what wasn't recorded first
A run summary's `recording` SHALL name exactly one of `failedAt`, the first run event's `seq` that wasn't recorded,
and `notice`, the code of a notice raised for the run that wasn't recorded, whichever failed first, with the error.

#### Scenario: A recording failure on a notice
- **WHEN** `status` reports a run whose end recorded that recording failed at the notice `run.silent`
- **THEN** its summary's `recording` has `notice` `run.silent` and the error, and no `failedAt`

#### Scenario: A recording that names both
- **WHEN** a run summary's `recording` has both `failedAt` and `notice`, or neither
- **THEN** it doesn't validate against the client protocol's run schema

### Requirement: A run summary that hasn't ended carries nothing from the run's end
A run summary whose `state` isn't `ended` SHALL carry no `transcript`, `transcriptFormat`, `stderr`, `error` or
`recording`, since troupe takes each from the run's end. The client protocol's run schema SHALL refuse such a summary,
and reading one SHALL fail, naming the field.

#### Scenario: A running run with a transcript
- **WHEN** a run summary has state `running` and a `transcript` and `transcriptFormat`
- **THEN** it doesn't validate against the client protocol's run schema, and reading it fails, naming `transcript`

#### Scenario: An interrupted run with standard error
- **WHEN** a run summary has state `interrupted` and a `stderr`
- **THEN** it doesn't validate against the client protocol's run schema, and reading it fails, naming `stderr`

#### Scenario: An unfinished run elsewhere with an error or a recording failure
- **WHEN** a run summary has state `unfinished-elsewhere` and an `error`, or a `recording`
- **THEN** it doesn't validate against the client protocol's run schema, and reading it fails, naming the field

#### Scenario: What troupe reports for a run that hasn't ended
- **WHEN** `status` reports a run whose `perform` is still alive
- **THEN** its summary carries none of `transcript`, `transcriptFormat`, `stderr`, `error` and `recording`, and
  validates against the client protocol's run schema

### Requirement: Config drop and keep are protocol commands
`config-drop` and `config-keep` SHALL be commands defined in the client protocol, each with a request and result
schema. Each request SHALL name one change id, and SHALL take `rehearse`. No request SHALL name an event, a segment
or a file.

#### Scenario: A request that names a segment
- **WHEN** a `config-drop` request holds a `segments` field
- **THEN** it is refused with `client.invalid-request`, naming the field

#### Scenario: Results validate
- **WHEN** a `config-drop` or `config-keep` call succeeds or is refused
- **THEN** its result or error validates against the protocol's schema for that call

#### Scenario: The notice validates
- **WHEN** a sweep reports `config.edit-abandoned`
- **THEN** the notice validates against the protocol's notice schema

### Requirement: Init's result names the actors and the flow it defined
An `init` result for an audition SHALL name each actor it defined, with its runner, in the flow's order, and the flow,
with its name, its `start` and its steps in the order they run, each with its id, its performer or tool, and its exits
with where each goes. A result with no audition SHALL name neither. No step and no actor in it SHALL carry approvers.

#### Scenario: An audition's result
- **WHEN** an `init` request with an audition on the `scripted` runner succeeds, or is rehearsed
- **THEN** its result's `actors` are `lead` and `reviewer`, each with runner `scripted`, and its `flow` is `review`
  with `start: lead` and the steps `lead` (performer `lead`, `done` to `reviewer`), then `reviewer` (performer
  `reviewer`, `done` to `approve`), then `approve` (tool `ask`, `keep` to `land`, `throw-away` to `discard`)
- **AND** the result carries no approvers, and a result that does doesn't validate against the `init` result schema

#### Scenario: Plain init names none
- **WHEN** an `init` request with no audition succeeds
- **THEN** its result has no `actors` and no `flow`

### Requirement: A tool's run's summary names its tool
A tool's run's summary SHALL carry `tool`, its name and inputs as typed values, in place of `actor`, and no runner,
stage, effect check, workspace or changes. A summary naming both an actor and a tool, or neither, SHALL NOT validate.
A tool's run's summary SHALL carry `error` exactly when its outcome is `could-not-start` (a reference resolved to a
value its tool input refuses, spec: step-references), so every surface can say why.

#### Scenario: A summary naming both
- **WHEN** a run summary has an `actor` and a `tool`
- **THEN** it doesn't validate against the client protocol's run schema

#### Scenario: A refused reference's run
- **WHEN** a tool's run ends `could-not-start` with `run.reference-refused`
- **THEN** its summary carries that error, and `troupe perform` or `troupe resume` shows it, naming the reference
  and what the input takes, and exits 1

### Requirement: A run summary carries its pause
A run summary SHALL carry `pause` exactly when its run paused: its cue and when it paused. For a time cue, once it was
resumed, it SHALL carry who resumed it, when, whether it was early and the reason when one was given. For an answer
cue, it SHALL carry the question as recorded and, once answered, `answered`: who answered, when, in which role, the
answer as a typed value, their reason and whether it was the recommendation. A tool's run's ended summary SHALL carry
its output as recorded values.

#### Scenario: A wait resumed early
- **WHEN** `status --json` reports a wait run resumed with `--now --reason "the build is green"`
- **THEN** its summary's `pause` holds the cue's due instant, and its resume by that person, early, with that reason,
  and its output holds `due`, `resumed` and `early` `yes`

#### Scenario: A question answered
- **WHEN** `status --json` reports an ask run that ada answered yes with "looks fine"
- **THEN** its summary's `pause` holds the question and `answered` by ada, as director, with `yes` and "looks fine",
  and its output holds the answer, the reason, who answered and the role

### Requirement: Perform's result names the work that landed after a tool step
When a flow ends on a tool step and the work so far lands, or its landing conflicts, perform's, resume's and answer's
results SHALL carry the summary of the actor run that held the work as `landing`, beside the last run's summary in
`run`. `landing` SHALL come only with `run`.

#### Scenario: Waits around an actor
- **WHEN** a flow of a wait, writer and a wait is performed, and the last wait ends
- **THEN** the result's `run` is the last wait's run and its `landing` is writer's run, with its changes accepted

#### Scenario: The audition answered keep
- **WHEN** the audition's flow waits at `approve`, and an answer request answers `keep`
- **THEN** the answer's result's `run` is `approve`'s run and its `landing` is `reviewer`'s run, with its changes
  accepted

### Requirement: Resume is a protocol command
`resume` SHALL be a client protocol call: its request names the performance or one of its runs, with `now`, a
`reason` and `rehearse`, and its result carries the carried-on performance as perform's result does. It SHALL send
perform's updates while it runs.

#### Scenario: Resume's messages
- **WHEN** a surface sends a resume request naming a paused performance once it's due
- **THEN** the core sends perform's updates for the remaining steps, and its result validates against the resume
  result schema

### Requirement: Question and answer are protocol calls
`question` SHALL be a client protocol query and `answer` a client protocol call, each request naming the performance
or one of its runs. `question`'s result SHALL carry the open question as recorded, the performance, the run, the step
and its number of steps, and when it was asked.

#### Scenario: Question's messages
- **WHEN** a surface sends a question request naming a performance that asks a yes-no question
- **THEN** its result validates against the question result schema, holding the question as recorded

### Requirement: An answer request gives one form and a reason
An `answer` request SHALL hold exactly one of a `value`, `choices`, `other` or `recommended`, a required `reason`, and
`rehearse`. Its result SHALL carry the carried-on performance as perform's result does, and the core SHALL send
perform's updates while it runs.

#### Scenario: Answer's messages
- **WHEN** a surface sends an answer request naming a performance that asks a yes-no question, with the value `yes`
  and a reason
- **THEN** the core sends perform's updates for the remaining steps, and its result validates against the answer
  result schema

#### Scenario: An answer given two ways
- **WHEN** an answer request has both `value` and `choices`
- **THEN** it doesn't validate against the answer request schema

#### Scenario: An answer with no reason
- **WHEN** an answer request has a `value` and no `reason`
- **THEN** it doesn't validate against the answer request schema

### Requirement: Status and perform's updates carry an open question
The status result SHALL carry `questions`: every open question that can be answered here, newest first, each with
its performance, run, what was performed, its step and number of steps, its role, its headline and when it was asked.
A performance waiting on a question SHALL carry a cue of kind `answer` naming the step, the tool, the role and the
headline. Perform's `Paused` update SHALL carry the cue it paused on, of either kind.

#### Scenario: Status's questions
- **WHEN** a flow asks at step 1 and a surface sends a status request
- **THEN** the result's `questions` holds it, and it validates against the status result schema

#### Scenario: Perform pausing on a question
- **WHEN** a flow's step 1 asks
- **THEN** perform sends a `Paused` update whose cue is of kind `answer`, with the role and the headline

### Requirement: Status's open question carries its limit
Each open question in the status result whose question has a limit SHALL carry its deadline, its `onTimeout` and
whether it's overdue as of the status request. One with no limit SHALL carry none of them.

#### Scenario: Status's overdue question
- **WHEN** a flow asks at step 1 with a limit whose deadline has passed, and a surface sends a status request
- **THEN** its entry in `questions` holds the deadline, `onTimeout` and `overdue: true`, and validates against the
  status result schema

#### Scenario: A question with no limit
- **WHEN** a flow asks at step 1 with no limit, and a surface sends a status request
- **THEN** its entry in `questions` holds no deadline, `onTimeout` or `overdue`

### Requirement: The logs result holds the answer to an agent's question
The `logs` result's `log`, and following's updates, SHALL hold an entry of kind `run-answered` for an answer to an
agent's question, after its `run-paused` entry: who answered, the role, the answer, their reason, whether it was the
recommendation, and when it was recorded. It SHALL have no `seq`.

#### Scenario: A log with an agent's question
- **WHEN** a client reads the `logs` result of writer's run, which called `ask` as call `c3` and was answered by ada
- **THEN** its `log` holds the `tool_call` event and the paused `result`, then an entry of kind `run-paused` whose cue
  holds the question, then one of kind `run-answered` naming ada, `director`, the answer and her reason, then the
  carried-on part's events
- **AND** the result validates against the `logs` result schema

### Requirement: An agent's open question names its actor
The question result, status's open questions and a waiting performance's cue SHALL carry `actor`, the actor whose
agent asked, for a question asked mid-step, and SHALL NOT carry it for a flow's `ask` step.

#### Scenario: Status's question from writer
- **WHEN** writer asks mid-step at step 1, and a surface sends a status request
- **THEN** the result's `questions` entry names `writer` as its actor, and validates against the status result schema

#### Scenario: A flow's ask step
- **WHEN** a flow's `ask` step asks at step 1, and a surface sends a status request
- **THEN** the result's `questions` entry has no `actor`

### Requirement: A run summary carries its landing conflict
A worktree run's summary SHALL carry `changes` with state `conflicted` while its landing conflict is open, with its
files, the role `director` and when it was recorded, and once settled, who settled it in that role and `holder`. Its
changes state SHALL be `went-on` for work a later step took on, and never `waiting`, `approved` or `rejected`.

#### Scenario: A conflicted landing
- **WHEN** `status --json` reports the landing run of a flow whose landing conflicted in `NOTES.md`
- **THEN** its summary's `changes` has state `conflicted`, files `NOTES.md`, role `director` and when it was recorded,
  and validates against the client protocol's run schema

#### Scenario: A settled conflict
- **WHEN** sam, who doesn't hold `director`, accepted that performance once `NOTES.md` applied
- **THEN** the summary's `changes` has state `accepted`, settled by sam in role `director` with `holder` false

#### Scenario: A step that went on
- **WHEN** `status --json` reports `lead`'s run after `reviewer` started on its work
- **THEN** its summary's `changes` has state `went-on`

#### Scenario: An old state
- **WHEN** a run summary's changes state is `waiting` or `approved`
- **THEN** it doesn't validate against the client protocol's run schema

### Requirement: Status and perform's results carry an open landing conflict
The status result's `cues` SHALL be every open landing conflict that can be settled here, newest first, each
with its performance, the landing run, what was performed, the role `director`, the files and when it was recorded.
A performance whose landing conflicts SHALL carry a cue of kind `landing` naming the role and the files, and
perform's, resume's and answer's results SHALL carry it when they stop there. Its fix SHALL name `troupe accept` and
`troupe discard` for the performance.

#### Scenario: Status's landing conflicts
- **WHEN** a flow's landing conflicted in `NOTES.md` and a surface sends a status request
- **THEN** the result's `cues` holds it, with the performance, the run, `director` and `NOTES.md`, and it
  validates against the status result schema

#### Scenario: Perform stopping at a conflict
- **WHEN** a perform request's flow ends and its landing conflicts in `NOTES.md`
- **THEN** perform's result carries a cue of kind `landing` with role `director` and `NOTES.md`, and validates
  against the perform result schema
