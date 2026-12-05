## ADDED Requirements

### Requirement: A run whose own history forked reads forked
A worktree run whose own events forked across merged branches SHALL read with its changes in the state `forked` and
every end it holds: each end's changes state as that branch alone reads it, when it was recorded, its branch, and its
event file. It SHALL show no single settle time or kept files, and status SHALL give the notice `run.forked` for it.
Status, logs and diff SHALL read it alike.

#### Scenario: Approved on one branch, rejected on another
- **WHEN** a one-step flow's run waits at its gate, a person approves it on one branch, which lands its work, and
  rejects it on another, and the branches are merged
- **THEN** `troupe status` and `troupe logs <run>` show its changes `forked`, with an `accepted` and a `rejected` end,
  each with its branch and file, and status gives the notice `run.forked` naming both

#### Scenario: Diff of a forked run
- **WHEN** `troupe diff <run>` names that run
- **THEN** it shows the run's work, with its changes `forked`, not either branch's state

### Requirement: troupe records nothing on a run whose own history forked
approve, reject, accept and discard naming a run whose own history forked, or its performance, SHALL be refused with
`performance.split`, recording nothing. No refusal a person sees SHALL tell them to record a settling event.

#### Scenario: Settling a forked run
- **WHEN** a person runs approve, reject, accept or discard naming that run or its performance
- **THEN** each is refused with `performance.split`, nothing is recorded, and its message doesn't mention a settling
  event

#### Scenario: Recording on a forked run's stream
- **WHEN** troupe would record on a run whose stream forked, in a way no decision refused first
- **THEN** it's refused with `events.stream-forked`, naming the run, in troupe's words, and its fix doesn't mention a
  settling event
