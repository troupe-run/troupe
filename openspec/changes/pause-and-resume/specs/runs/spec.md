# Spec Delta

## MODIFIED Requirements

### Requirement: A run's start always records its workspace
An actor's run's start SHALL always record its workspace, and SHALL NOT record a worktree's clone mechanisms, which
are recorded once the worktree is made. A start without its workspace, or with clone mechanisms in it, SHALL NOT
validate. A tool's run has no workspace, and its start SHALL NOT record one.

#### Scenario: A start without its workspace
- **WHEN** an actor's run's start payload has no `workspace`
- **THEN** it doesn't validate against the run's start schema

#### Scenario: A start that holds clone mechanisms
- **WHEN** a worktree run's start payload holds `clones` in its workspace
- **THEN** it doesn't validate against the run's start schema, since a run's clone mechanisms are recorded only when
  its worktree is made

#### Scenario: A tool's run with a workspace
- **WHEN** a run's start payload names a tool and holds a `workspace`
- **THEN** it doesn't validate against the run's start schema

### Requirement: A run's state is derived, never recorded as running
A run SHALL be `ended` when its end is recorded, and `waiting` while it's paused on a cue with no end. Otherwise it
SHALL be `running` while the `perform` that runs it is alive in this clone, `interrupted` when that `perform` has gone
without recording an end, and `unfinished-elsewhere` when it was started in another clone. Nothing SHALL be recorded
on behalf of an interrupted run.

#### Scenario: Perform is killed
- **WHEN** the process running `perform` is killed while its run is going
- **THEN** `status` shows the run as `interrupted`, with the notice `run.interrupted`
- **AND** no end is recorded for it

#### Scenario: Perform has ended while the OS still holds its lease
- **WHEN** the process running `perform` has ended without recording an end, and the run's lease still reads as held
  because the OS hasn't yet released the ended process's lock
- **AND** `status` runs in the same pid namespace as that `perform` did
- **THEN** `status` shows the run as `interrupted`, with the notice `run.interrupted`

#### Scenario: A held lease from another pid namespace
- **WHEN** a run's lease is held, and the `perform` holding it runs in another pid namespace than `status`, such as
  a container sharing the theatre, so its process id names nothing where `status` runs
- **THEN** `status` shows the run as `running`

#### Scenario: A run from another clone
- **WHEN** a run's start and events arrive by a merge, with no end, from a clone where it was started
- **THEN** `status` shows the run as `unfinished-elsewhere`, with the notice `run.unfinished-elsewhere`

#### Scenario: A paused run
- **WHEN** a wait step's run has paused and `perform` has exited 4
- **THEN** `status` shows the run as `waiting`, with no notice

## ADDED Requirements

### Requirement: A run's start names an actor or a tool
A run's start SHALL name exactly one of an actor, with its runner, stage, effect check, direction and workspace, or a
tool, with its inputs as typed values. A start naming both, or neither, SHALL NOT validate.

#### Scenario: A tool's run's start
- **WHEN** a flow's wait step starts
- **THEN** its run's start names the tool `wait` and its input `for` as a duration, its step and the config version,
  and no actor, runner, stage or workspace

#### Scenario: A start naming both
- **WHEN** a run's start payload names an actor and a tool
- **THEN** it doesn't validate against the run's start schema

### Requirement: A paused run records its pause and its resume
A run SHALL record at most one pause, before its end, and a resume only after its pause, before its end. A tool's run
that paused SHALL be ended only after its resume, or `cancelled` when its performance is discarded. Any other order
SHALL be refused as out of sequence.

#### Scenario: A resume with no pause
- **WHEN** troupe would record a resume on a run that never paused
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

#### Scenario: Ending a run still paused
- **WHEN** troupe would record a `succeeded` end of a tool's run that paused and wasn't resumed
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

#### Scenario: Cancelling a paused run
- **WHEN** a paused performance is discarded
- **THEN** its paused run's end is recorded `cancelled`, with no resume

### Requirement: A run approved to keep at the end is settled at the landing
A run whose changes were approved to be kept at the flow's end SHALL NOT be settled by that approval: it SHALL then
record its landing, an acceptance, or a pass and cue followed by an acceptance or a rejection, or a discard of the
performance's work. A run approved to go on SHALL stay as settled as today.

#### Scenario: A pass after an approval to keep at the end
- **WHEN** writer's run was approved to keep at the end, and the work conflicts at the landing
- **THEN** writer's run records the gate's pass to `director` and a cue, after its approval

#### Scenario: A pass after an approval to go on
- **WHEN** troupe would record a pass on a run approved to go on to the next step
- **THEN** it is refused with `run.out-of-sequence`
