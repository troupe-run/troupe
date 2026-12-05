# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: A tool's run's summary names its tool
A tool's run's summary SHALL carry `tool`, its name and inputs as typed values, in place of `actor`, and no runner,
stage, effect check, workspace or changes. A summary naming both an actor and a tool, or neither, SHALL NOT validate.

#### Scenario: A summary naming both
- **WHEN** a run summary has an `actor` and a `tool`
- **THEN** it doesn't validate against the client protocol's run schema

### Requirement: A run summary carries its pause
A run summary SHALL carry `pause` exactly when its run paused: its cue, when it paused, and, once it was resumed, who
resumed it, when, whether it was early and the reason when one was given. A tool's run's ended summary SHALL carry its
output as typed values.

#### Scenario: A wait resumed early
- **WHEN** `status --json` reports a wait run resumed with `--now --reason "the build is green"`
- **THEN** its summary's `pause` holds the cue's due instant, and its resume by that person, early, with that reason,
  and its output holds `due`, `resumed` and `early` `yes`

### Requirement: Resume is a protocol command
`resume` SHALL be a client protocol call: its request names the performance or one of its runs, with `now`, a
`reason` and `rehearse`, and its result carries the carried-on performance as perform's result does. It SHALL send
perform's updates while it runs.

#### Scenario: Resume's messages
- **WHEN** a surface sends a resume request naming a paused performance once it's due
- **THEN** the core sends perform's updates for the remaining steps, and its result validates against the resume
  result schema
