## MODIFIED Requirements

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

## ADDED Requirements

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
The status result SHALL carry `landings`: every open landing conflict that can be settled here, newest first, each
with its performance, the landing run, what was performed, the role `director`, the files and when it was recorded.
A performance whose landing conflicts SHALL carry a cue of kind `landing` naming the role and the files, and
perform's, resume's and answer's results SHALL carry it when they stop there. Its fix SHALL name `troupe accept` and
`troupe discard` for the performance.

#### Scenario: Status's landing conflicts
- **WHEN** a flow's landing conflicted in `NOTES.md` and a surface sends a status request
- **THEN** the result's `landings` holds it, with the performance, the run, `director` and `NOTES.md`, and it
  validates against the status result schema

#### Scenario: Perform stopping at a conflict
- **WHEN** a perform request's flow ends and its landing conflicts in `NOTES.md`
- **THEN** perform's result carries a cue of kind `landing` with role `director` and `NOTES.md`, and validates
  against the perform result schema
