## RENAMED Requirements

- FROM: `### Requirement: A run settled at a gate can't be settled again`
- TO: `### Requirement: A run's settled changes can't be settled again`

## MODIFIED Requirements

### Requirement: A run's settled changes can't be settled again
Once a run's changes are `accepted` or `discarded`, a later `accept` or `discard` SHALL be refused with
`run.changes-settled`, naming what was done and when. A run whose work went on SHALL be settled only with its
performance, whole.

#### Scenario: Accepting a rejected run
- **WHEN** a person discards a performance's conflicted landing, so it ends `rejected`, and then accepts its landing
  run
- **THEN** the accept is refused with `run.changes-settled`, naming the discard

### Requirement: Work already in the working tree is kept, not applied twice
When a run's work doesn't apply because it's already in the working tree, accept and the landing check SHALL record
it kept without applying it again.

#### Scenario: troupe's keep applied it, then failed to record
- **WHEN** troupe's landing check applied a flow's work and then failed to record, and a person runs `troupe
  accept <performance>`
- **THEN** the acceptance is recorded, the files are unchanged, and the performance ends `completed`

## ADDED Requirements

### Requirement: A run's worktree stays until its changes are settled
A run's worktree SHALL stay in place after the run ends, including the files git ignores, until its changes are
accepted or discarded, by a person, by the landing check (spec: landing-check), or by a flow's `discard` end. It SHALL
stay while the run is interrupted, its flow waits, or its landing conflict is open. troupe SHALL NOT remove a worktree
for any other reason.

#### Scenario: Ignored output survives the run
- **WHEN** a worktree run writes `build/out.bin`, which git ignores, and ends
- **THEN** `build/out.bin` is still in the run's worktree, and `status <run>` names the worktree's path

#### Scenario: A run whose landing conflicted
- **WHEN** a flow's landing run's work conflicts with `NOTES.md` in the working tree
- **THEN** its worktree is still there, and `status <run>` names its path

#### Scenario: A flow waiting on a question
- **WHEN** the audition's flow waits at its `approve` step for `director`
- **THEN** `reviewer`'s worktree is still there, and `status <run>` names its path

### Requirement: A worktree run's changes have a state
A run summary SHALL give a worktree run's changes a state: `pending` (a diff nothing has settled), `went-on` (its
work went on to a step that started on it), `conflicted` (its landing conflict is open), `accepted` or `discarded`
(once recorded), `none` (it changed nothing), or `uncaptured` (capturing failed, or the run was interrupted). A run
that didn't use a worktree SHALL have no changes state.

#### Scenario: After a run
- **WHEN** a worktree run that changed one file has ended `failed`
- **THEN** `status <run>` shows its changes as `pending`, with the diff's reference and the worktree's path

#### Scenario: A run in place
- **WHEN** a run's actor has workspace `theatre`
- **THEN** its summary has workspace `theatre` and no changes

#### Scenario: An interrupted run
- **WHEN** a worktree run's `perform` is killed
- **THEN** `status <run>` shows its changes as `uncaptured`, with the worktree's path

#### Scenario: Work that went on
- **WHEN** `lead` changed one file and exited `done`, and `reviewer` started on its work
- **THEN** `status <lead's run>` shows its changes as `went on`

#### Scenario: A step whose next step never started
- **WHEN** `lead` exited `done`, and the performance was cancelled before `reviewer` started
- **THEN** `status <lead's run>` shows its changes as `pending`, and `troupe accept <performance>` or
  `troupe discard <performance>` settles them whole

#### Scenario: A conflicted landing
- **WHEN** a flow's landing conflicts in `NOTES.md`
- **THEN** `status <run>` shows the landing run's changes as `conflicted: NOTES.md`, with the diff's reference and the
  worktree's path

#### Scenario: Thrown away
- **WHEN** a person answers the audition's `approve` step `throw-away`
- **THEN** `status <run>` shows `reviewer`'s changes as `discarded`, with when, and no worktree

## REMOVED Requirements

### Requirement: The worktree is kept until the changes are accepted or discarded
**Reason**: Its scenarios waited at a gate, which no longer exists (#898); the rule is unchanged.
**Migration**: See "A run's worktree stays until its changes are settled".

### Requirement: A run's changes have a state
**Reason**: Gates are removed (#898): `waiting` and `rejected` go, and `went-on` and `conflicted` are new.
**Migration**: See "A worktree run's changes have a state".

### Requirement: Accept and discard leave an open cue to its answer
**Reason**: Gates are removed (#898): there's no cue that only approve or reject may answer. A landing conflict, the
one cue a run's changes can have, is settled by accept and discard themselves.
**Migration**: Run `troupe accept` or `troupe discard` on a conflicted landing (spec: landing-check).
