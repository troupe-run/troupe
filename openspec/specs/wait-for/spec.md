# wait-for Specification

## Purpose

Capability: `cap:flows`, `cap:cues`, `cap:plugins`

Defines `wait-for`: a flow step, or an agent's call mid-step, that waits for a pull request outside troupe to be
opened, ready, blocked, merged or closed; when troupe asks its source (as it starts and once on each `troupe resume`),
what it records of each answer, its time limit, and what the next step is told.

## Requirements

### Requirement: wait-for waits for a pull request's transition
`wait-for` SHALL take `source`, a source troupe knows (`github`); `pr`, a whole number from 1; `transition`, one of
`opened`, `ready`, `blocked`, `merged` and `closed`; and optionally `repo`, the host's name for the repository
(`owner/name`). Without `repo`, the repository SHALL be the theatre's `origin` remote. `pr` MAY be a reference to a
performance's input or an earlier step's output (spec: step-references). It SHALL pause until troupe sees the
transition has happened.

#### Scenario: A flow step waiting for a merge
- **WHEN** a person sets a flow whose step 2 is `{tool: wait-for, with: {source: github, pr: {step: write, output:
  pr}, transition: merged}}`, and step 1, id `write`, is writer, whose actor declares the output `pr`, a number
- **THEN** config holds the flow

#### Scenario: An unknown source
- **WHEN** a person sets a flow whose wait-for step has `source: gitlab`
- **THEN** it is refused, naming the step, `with.source` and the sources troupe has, github, and nothing is recorded

#### Scenario: An unknown transition
- **WHEN** a person sets a flow whose wait-for step has `transition: approved`
- **THEN** it is refused, naming `with.transition` and the five transitions

#### Scenario: A pr that isn't a whole number
- **WHEN** a person sets a flow whose wait-for step has `pr: 12.5`
- **THEN** it is refused, naming `with.pr` and that it takes a whole number from 1

### Requirement: wait-for is checked when its step starts
When a wait-for step starts, troupe SHALL ask the source once whether the transition has happened. If it has, the
step SHALL end with its output and the next step SHALL start, without a pause. If it hasn't, the run SHALL pause, and
`perform` SHALL exit 4, naming the pull request, the transition, its state and when it was checked, and `troupe
resume`. Nothing SHALL check it again by itself.

#### Scenario: Already merged
- **WHEN** a flow's wait-for step for PR 12 to merge starts, and PR 12 was merged at 10:31 by ada
- **THEN** the step ends without a pause, its output names PR 12, merged, ada and 10:31, and the next step starts

#### Scenario: Not merged yet
- **WHEN** the same step starts at 10:42 and PR 12 is open
- **THEN** the run pauses, and perform exits 4 saying it's waiting for PR #12 to merge (open, checked 10:42) and
  naming `troupe resume`

### Requirement: Resume checks once, and is refused while it hasn't happened
`troupe resume` on a performance waiting for a transition SHALL ask the source once. If the transition has happened,
the run SHALL carry on, as a resumed wait does. If it hasn't, resume SHALL be refused with
`performance.still-waiting`, naming the pull request, the transition, its state and when it was checked, and the
performance SHALL still wait. `troupe resume --now` SHALL be refused for it, saying a wait-for carries on only when
troupe sees the transition, and SHALL ask no source.

#### Scenario: Resumed after the merge
- **WHEN** ada merges PR 12 at 10:31 and a person runs `troupe resume <performance>` at 10:50
- **THEN** troupe sees it merged, the wait-for step ends, and the next step starts

#### Scenario: Resumed too soon
- **WHEN** a person runs `troupe resume <performance>` at 10:42 and PR 12 is still open
- **THEN** it is refused, "still waiting for PR #12 to merge (open, checked 10:42 UTC)", and the performance still waits

#### Scenario: Cut short
- **WHEN** a person runs `troupe resume <performance> --now --reason "merged by hand"`
- **THEN** it is refused, saying a wait-for can't be cut short and to run `troupe resume` without `--now`, and the
  source isn't asked

### Requirement: What troupe sees is recorded by the source's system actor
Each answer the source gives SHALL be recorded as `Run.Observed` on the waiting run: the source, the pull request and
its repository, the transition, whether it has happened, the pull request's state and when the source saw it, and,
once it has happened, when and who by. Its lineage's actor SHALL be a `system` actor naming the source and the
machine, `<source>@<host>`, inside the command of the person whose perform or resume made the check. A check that
fails SHALL record no observation.

#### Scenario: The merge observed
- **WHEN** resume finds PR 12 merged by ada at 10:31, on the machine build-01
- **THEN** the run records `Run.Observed` by `system` actor `github@build-01`, naming PR 12, merged, ada and 10:31,
  before its resume

#### Scenario: A check that found it open
- **WHEN** resume at 10:42 finds PR 12 open
- **THEN** the run records `Run.Observed` by `github@build-01`, not reached, its state open, seen at 10:42, and resume
  is refused

### Requirement: Status and logs show the last check without asking the source
`troupe status` SHALL show a performance waiting for a transition as `step <step> (wait-for): waiting for PR #<n> to
<transition phrase> (<status>, checked <time>)`, or `(not checked yet)` when no check has answered, and `step <step>:
<actor> called wait-for: …` for a mid-step wait, from the record alone. `troupe logs` SHALL show each observation in
order among the run's events. Neither SHALL start a source.

#### Scenario: Status after a check
- **WHEN** a person runs `troupe status` at 11:00 after resume found PR 12 open at 10:42
- **THEN** the line says `step merged (wait-for): waiting for PR #12 to merge (open, checked 10:42)`, and no source is
  started

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` for the same performance
- **THEN** its cue names the step `merged`, `wait-for`, the kind `event`, the source, PR 12 and its repository, `merged`, and
  the last state, open, with when it was seen

#### Scenario: Logs of an agent's wait-for
- **WHEN** a person runs `troupe logs` on an agent's run whose wait-for was checked at the call, refused once, and
  carried on
- **THEN** it shows, among the run's events, the observation at the call, the pause, the refused resume's
  observation, the observation of the merge, the resume and the end, in that order

#### Scenario: Logs of a wait-for step
- **WHEN** a person runs `troupe logs` on a flow whose wait-for step was checked at the start, refused once, and
  carried on
- **THEN** the step's run shows its pause and its resume, then each observation, by the source's actor, in the
  order they were recorded

### Requirement: wait-for's output is typed and is the next step's brief
`wait-for`'s output SHALL be `pr`, `repo` (as the source resolved it), `transition`, `at` (when it happened, as the
host reports it, in UTC; for `blocked`, when it was seen blocked), `by` (who did it, when the host names someone)
and, for `blocked`, `reasons`. The next step's brief SHALL say it in a sentence naming the pull request, the
transition, who and when.

#### Scenario: The step after a merge
- **WHEN** wait-for saw PR 12 merged by ada at 10:31 UTC on 5 December 2026, and the step `review`, after it, starts
- **THEN** reviewer's direction says "PR #12 merged by ada at 10:31 UTC on 2026-12-05", and
  `.troupe/performance/2-merged/output.json` holds the typed output

#### Scenario: Blocked
- **WHEN** wait-for for `blocked` sees PR 12 conflicting and failing a required check at 10:42
- **THEN** its output's `reasons` are `conflict` and `failing-check`, it has no `by`, and its `at` is 10:42

### Requirement: An agent can call wait-for mid-step
An actor whose `tools` list `wait-for` SHALL be offered it mid-step, with the same inputs (`pr` a number, never a
reference). A malformed call SHALL be an error result in the same turn, and so SHALL a call naming a source troupe
doesn't know (naming the ones it knows); the agent goes on. A valid call SHALL be checked against the source as a step's start is: already
happened, the agent carries on at once with the output as the call's result; not yet, its run pauses until a resume
sees it.

#### Scenario: An agent waits for its own pull request
- **WHEN** writer, offered `wait-for`, calls it for PR 12 to merge and PR 12 is open
- **THEN** writer's run pauses, `perform` exits 4, and status shows `step write: writer called wait-for: waiting for PR
  #12 to merge (open, checked <time>)`

#### Scenario: An unknown source mid-step
- **WHEN** writer calls wait-for with `source: gitlab`
- **THEN** the call's result is an error naming the sources troupe knows, github, and writer goes on

### Requirement: A pull request that isn't there is an error
When the source answers that the pull request, or its repository, isn't there, or the theatre has no `origin` and no
`repo` is given: a flow's step SHALL fail with the notice `wait-for.no-such-pr`, naming the pull request, the
repository and the source's problem, and the performance with it; an agent's call SHALL get an error result with the
same problem and fix, and its run SHALL carry on. At a resume, it SHALL refuse the resume with the source's error, and
the performance SHALL still wait.

#### Scenario: A flow step for a PR that doesn't exist
- **WHEN** a flow's wait-for step starts for PR 999, which doesn't exist
- **THEN** the step fails with `wait-for.no-such-pr`, naming PR 999 and the repository, and the performance fails

#### Scenario: An agent's call for a PR that doesn't exist
- **WHEN** writer calls wait-for for PR 999
- **THEN** troupe records writer's pause and troupe's resume at once, writer's call result is an error naming PR 999,
  and writer goes on

### Requirement: A source that can't be checked leaves the step waiting
When a wait-for step starts, or an agent calls it, and the source can't answer (it can't be reached, it refuses or
can't find the credential, it isn't installed, it times out, or it breaks the contract), the run SHALL pause as for
a transition not yet seen, with the notice `wait-for.not-checked` carrying the source's problem and fix, and no
observation. A resume whose check fails SHALL be refused with the source's error, record nothing, and leave the
performance waiting.

#### Scenario: GitHub unreachable at the start
- **WHEN** a wait-for step starts and the GitHub source answers `source.unavailable`
- **THEN** the run pauses, perform prints the `wait-for.not-checked` notice and exits 4, and status says `(not checked
  yet)`

#### Scenario: The credential refused at a resume
- **WHEN** a person resumes a waiting wait-for and the source answers `source.credential-refused`
- **THEN** resume is refused with that error, nothing is recorded, and the performance still waits

### Requirement: A wait-for can have a time limit that fails its step
A wait-for step MAY set `timeout` beside `tool:`, in a question's form, recorded with the pause. A wait-for step's
`onTimeout` SHALL be refused, with the fix that routes its `timeout` exit; an actor's and the theatre's
`waitFor.onTimeout`, for an agent's mid-step call, SHALL take only `fail`. A resume at or after the deadline that
doesn't see the transition SHALL record the observation and `wait-for.timed-out`, and the step SHALL exit `timeout`;
one that sees it SHALL carry on.

#### Scenario: A limit set
- **WHEN** a person sets a wait-for step with `timeout: 2d`
- **THEN** config holds it, and its pause records the limit with its deadline

#### Scenario: Recommendation refused
- **WHEN** a person sets a wait-for step with `onTimeout: recommendation`, or `onTimeout: fail`
- **THEN** it is refused, naming the step's `onTimeout` and that its deadline takes its `timeout` exit, with the fix
  `troupe config set flows.<flow>.steps.<step>.next.timeout <step or end>`, and nothing is recorded

#### Scenario: Still open after the deadline
- **WHEN** a person resumes after the deadline and PR 12 is still open, and the step routes no `timeout`
- **THEN** the observation and `wait-for.timed-out` are recorded, the step exits `timeout`, and the performance ends
  `timed-out`

#### Scenario: Merged, seen after the deadline
- **WHEN** a person resumes after the deadline and PR 12 was merged
- **THEN** the step ends with its output and the next step starts

### Requirement: A wait-for's limit resolves through the step, the actor and the theatre
The theatre and an actor MAY set a wait-for's `timeout` and `onTimeout` in a `waitFor` group. Each setting SHALL
resolve from the step, else the actor (for its agent's mid-step call), else the theatre, else no limit; a step's or
an actor's `timeout: never` SHALL be no limit whatever the theatre sets. A question's settings SHALL NOT limit a
wait-for.

#### Scenario: Recommendation refused on the theatre or an actor
- **WHEN** a person sets `theatre.waitFor.onTimeout=recommendation`, or an actor's `waitFor.onTimeout`
- **THEN** it is refused, naming that setting and that a wait-for has no recommendation to take, and nothing is
  recorded

#### Scenario: The theatre's limit
- **WHEN** the theatre sets `waitFor.timeout: 1h`, and a wait-for step, or an agent's call, sets none
- **THEN** its pause records a one-hour limit from the theatre, which fails the step

#### Scenario: The actor's limit wins mid-step
- **WHEN** the theatre sets `waitFor.timeout: 1h`, the actor `waitFor.timeout: 2h`, and its agent calls wait-for
- **THEN** its pause records a two-hour limit from the actor; with the actor's `never`, it records none

#### Scenario: A question's settings don't limit a wait
- **WHEN** the theatre's or the actor's `questions` set a timeout, and no `waitFor` does
- **THEN** a wait-for's pause records no limit

### Requirement: Discarding a wait-for removes its work as any pause does
Discarding a performance waiting for a transition SHALL end the waiting run `cancelled` and remove its work, as
discarding any paused performance does, and SHALL ask no source.

#### Scenario: Discarded while waiting
- **WHEN** a person discards a performance waiting on a wait-for step
- **THEN** the run ends cancelled, the performance is rejected, and no source is started

### Requirement: A rehearsed wait-for shows what it would ask, and asks nothing
A rehearsal of a flow SHALL show each wait-for step's source, its endpoint with where that came from, the repository
it would ask about (the step's `repo`, or the theatre's `origin` remote), where its credential would be read from
(never its value), and its time limit, or no limit. It SHALL NOT ask the source, nor any tool for a credential.

#### Scenario: A wait-for on the theatre's remote
- **WHEN** a person rehearses a flow whose wait-for step names no `repo`, in a theatre whose `origin` is a GitHub
  repository
- **THEN** the rehearsal shows the source `github`, its endpoint and where it came from, and the `origin` remote as
  the repository, and the source sees no request

### Requirement: A rehearsed wait-for shows the notice its start would carry
When a wait-for's repository can't be named, or its source's settings or credential variable can't be used, a
rehearsal SHALL show the notice the step would fail or pause with when it starts, with that notice's code, and SHALL
NOT be refused for it.

#### Scenario: A wait-for with no repository to ask about
- **WHEN** a person rehearses a flow whose wait-for step names no `repo`, in a theatre with no `origin` remote
- **THEN** the rehearsal shows the step would fail with `wait-for.no-such-pr`, naming `source.no-remote`'s problem
  and fix, and nothing is recorded

#### Scenario: A wait-for whose source setting is malformed
- **WHEN** the source's endpoint variable is set to a value troupe refuses, and a person rehearses the flow
- **THEN** the rehearsal shows the step would pause unchecked with `wait-for.not-checked`, naming the variable's
  problem, and nothing is recorded

### Requirement: A wait-for whose limit fails its step exits timeout
When `troupe resume` fails a wait-for step at or after its deadline, the step's run SHALL record exit `timeout`, in
the batch of its `failed` end, and the exit SHALL go where the step routes it. A wait-for that sees its transition
SHALL exit `done`.

#### Scenario: Still open after the deadline
- **WHEN** a person resumes the wait-for step `merged` after its deadline and PR 12 is still open
- **THEN** `merged`'s run ends `failed` and records exit `timeout`, and the performance ends `timed-out`

#### Scenario: Merged before the deadline
- **WHEN** a person resumes the wait-for step `merged` and PR 12 was merged
- **THEN** `merged`'s run ends with its output and records exit `done`, and the next step starts

#### Scenario: A timeout routed
- **WHEN** the wait-for step `merged` has `next: {done: deploy, timeout: chase}` and resume finds PR 12 still open
  after its deadline
- **THEN** `merged`'s run exits `timeout`, and the step `chase` starts
