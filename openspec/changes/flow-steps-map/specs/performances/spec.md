# Spec Delta

## MODIFIED Requirements

### Requirement: A performance's start is recorded with its first run's start
A performance's start SHALL be recorded in the same batch as its first run's start, so that neither is ever recorded
without the other. It SHALL hold what was performed (`actor` or `flow`, and its name), its `start`, its steps by id (each
one's performer or tool, `next`, exits, and a worktree actor step's approvers with their source, `actor` or
`default`), the direction's reference, the config version, and its typed inputs, empty when it has none.

#### Scenario: The start of an actor's performance
- **WHEN** a person performs `tester`, which sets no approvers and works in a worktree, with direction `fix the tests`
- **THEN** the performance's start says an actor named `tester` was performed, with `start: tester` and one step
  `tester` whose performer is `tester`, whose `done` lands, and whose approvers are `troupe, director` from the
  `default`
- **AND** its direction reference is the run's direction reference, and its config version is the run's

#### Scenario: The start of a flow's performance
- **WHEN** a person performs the flow `review` (`write` by writer, then `review` by reviewer, whose actor sets
  `approvers: [director]`)
- **THEN** the performance's start says a flow named `review` was performed, with `start: write`, the step `write`
  whose `done` goes on to `review` and whose approvers come from `default`, and the step `review` whose `done` lands
  and whose approvers are `director` from `actor`; each step's `failed` and `timeout` end the performance

#### Scenario: A start that can't be recorded
- **WHEN** a performance's batch can't be written because the config version it names is gone
- **THEN** neither the performance's start nor the run's start is recorded, and no worktree is made

#### Scenario: The start of a flow's performance with inputs
- **WHEN** a person performs the flow `release`, which declares `pr`, a number, with `--input pr=12`
- **THEN** the performance's start holds the input `pr` as the number 12, typed

#### Scenario: An actor's performance has no inputs
- **WHEN** a person performs `tester`
- **THEN** the performance's start holds empty inputs

### Requirement: A run's start names its step
A run's start SHALL name its step by the step's id, and its `seq`, its place in the order its performance's runs
started, counting from 1. A run after the first SHALL also name the run before it and the exit that run took. A
one-actor perform's step SHALL be named for its actor.

#### Scenario: An actor's run
- **WHEN** a person performs `tester`
- **THEN** the run's start names the step `tester` and seq 1, names no run before it, and the run's lineage names the
  performance

#### Scenario: A flow's second run
- **WHEN** the flow `review` (`write`, then `review`) reaches `review`
- **THEN** reviewer's run start names the step `review`, seq 2, and writer's run with exit `done` as where it came
  from, and its lineage names the same performance as writer's

### Requirement: A run is listed and summarised with its performance
`status` SHALL list one line per performance. A performance of one step SHALL be listed as its run, naming the
performance; a flow's line SHALL show its name and progress (the running, waiting or failed step, by its id, or its
end), with each of its runs on its own indented line. Every run summary SHALL name the run's performance and its step.

#### Scenario: Status names the performance and step
- **WHEN** a person runs `status <run>` for a run started by `troupe perform tester`
- **THEN** its summary names the performance `perform` printed, and the step `tester`

#### Scenario: Perform's result names the performance
- **WHEN** a person performs `tester` and its run ends
- **THEN** the run summary in perform's result names the performance and the step `tester`

#### Scenario: A flow waiting at a step
- **WHEN** the flow `review` waits after its step `write` and a person runs `troupe status`
- **THEN** one line names the performance, `review` and `waiting at step write`, and writer's run is listed under it

## ADDED Requirements

### Requirement: A performance's start is decided by its flow's decider
A perform's start SHALL be decided by the flow's decider, from the plan, the config version it requires and the checks
only this clone can make, as every other command on a flow is. What it records SHALL be checked by the event store,
by the store's own rules, before its first effect, the first step's worktree. A rehearsal SHALL run the same decision
and check, and record nothing.

#### Scenario: A start the store would refuse
- **WHEN** a person performs `review` and the store would refuse the start's batch
- **THEN** perform is refused with the store's error before any worktree is made, and nothing is recorded

#### Scenario: A rehearsal the store would refuse
- **WHEN** a person rehearses `review` while the store would refuse the start's batch
- **THEN** the rehearsal is refused with the same error, and nothing is recorded

### Requirement: An error names each settle command once, from the flow's decider
Every command an error's fix names to settle a performance's or a run's work SHALL come from the flow's decider, and
SHALL appear once in the fix.

#### Scenario: A run whose end couldn't be recorded
- **WHEN** a step's run can't start, its end can't be recorded either, and perform fails with `run.recording-failed`
- **THEN** the fix names `troupe discard <performance>` (or `<run>` for one actor's) once, as the decider gives it

#### Scenario: A flow left part-way
- **WHEN** perform fails at `review`'s worktree after `write` changed files
- **THEN** the fix names `troupe accept <performance>` and `troupe discard <performance>`, each once

### Requirement: A performance recorded by an older troupe reads as history, and only discard settles it
A performance recorded before this troupe's record shape SHALL be shown by `troupe status` and `troupe logs` as
recorded, marked `recorded by an older troupe`. While it's open, every command that would carry it on or settle it
SHALL be refused with `performance.recorded-before`, whose fix is `troupe discard <performance>`, and `troupe discard`
SHALL discard it. Nothing SHALL be recorded in the older shape.

#### Scenario: An ended old performance
- **WHEN** a theatre holds a performance that ended `completed` before the upgrade, and a person runs `troupe status`
- **THEN** it's listed with its runs and outcome, marked `recorded by an older troupe`, and no command is suggested

#### Scenario: An open old performance
- **WHEN** a performance recorded before the upgrade waits at a gate, and a person runs `troupe approve <performance>`
- **THEN** it is refused with `performance.recorded-before`, whose fix is `troupe discard <performance>`, and nothing
  is recorded

#### Scenario: Discarding an open old performance
- **WHEN** a person runs `troupe discard <performance>` on that performance
- **THEN** its worktrees are removed, its discard and end are recorded in this troupe's shape, and status shows it
  ended as history
