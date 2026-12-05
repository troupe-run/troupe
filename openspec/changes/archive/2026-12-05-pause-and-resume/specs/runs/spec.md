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
