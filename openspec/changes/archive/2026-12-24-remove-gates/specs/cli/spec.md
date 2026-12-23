## ADDED Requirements

### Requirement: Perform says a landing conflict waits, and why it exits 4
When `troupe perform`'s runs succeed and its landing conflicts, its message on standard error SHALL say the runs
succeeded, name the files that conflict and the role the conflict waits for, and say that exit 4 means waiting, not
failure. It SHALL name `troupe accept <performance>`, once the work applies, and `troupe discard <performance>`.

#### Scenario: A landing that conflicts
- **WHEN** a one-actor performance p2 of writer ends `succeeded`, and its changes conflict with the person's
  `NOTES.md`
- **THEN** standard error says `performance p2: the landing conflicts in NOTES.md: troupe accept p2 once it applies,
  or troupe discard p2`
- **AND** it says exit 4 means waiting, not failure, and `troupe perform` exits 4

#### Scenario: A clean landing exits 0
- **WHEN** a one-actor performance of writer ends `succeeded`, and its changes apply cleanly
- **THEN** its changes are in the person's files, unstaged, and `troupe perform` exits 0

### Requirement: Perform says where a worktree run works and what became of its work
`troupe perform` SHALL show, on standard error before the first event, the workspace of a worktree run with its
path. A rehearsal SHALL show the workspace it would use. At a performance's end, the CLI SHALL say what became of its
work: landed, naming the files; conflicting at the landing, naming the files and how to settle it; or pending,
naming how to see, accept or discard it.

#### Scenario: The end of a worktree run
- **WHEN** a worktree run ends `failed` with changes
- **THEN** standard error names the worktree and the commands `troupe diff`, `troupe accept` and `troupe discard` for
  the run

#### Scenario: The end of a run that landed
- **WHEN** a worktree run ends `succeeded` and the landing check applies its changes to `src/a.txt` cleanly
- **THEN** standard error says its changes landed, naming `src/a.txt`

#### Scenario: The end of a run whose landing conflicts
- **WHEN** a worktree run's landing conflicts in `src/a.txt`
- **THEN** standard error says the landing conflicts in `src/a.txt`, names the worktree, and names `troupe diff`,
  `troupe accept` and `troupe discard` for the performance

#### Scenario: Rehearsing a worktree perform
- **WHEN** a person runs `troupe perform tester --rehearse` for an actor whose workspace is `worktree`
- **THEN** it shows workspace `worktree` and the base commit it would use
- **AND** no worktree is made

### Requirement: troupe approve and troupe reject say what replaced them
Until 1.0, `troupe approve` and `troupe reject`, with any arguments, SHALL be refused with `cli.removed`, exit 2,
without calling the core, recording nothing. The problem SHALL say the command went in 0.8.0 because an approval is a
flow's step now, and the fix SHALL name `troupe answer`, `troupe accept` and `troupe discard`. Its details SHALL name
the command. No other command SHALL be refused with `cli.removed`.

#### Scenario: Approving
- **WHEN** a person runs `troupe approve p2 --reason "fine"`
- **THEN** it exits 2 with `cli.removed`: "troupe approve went in 0.8.0: an approval is a flow's step now"
- **AND** its fix says to answer the step's question with `troupe answer`, or settle held work with `troupe accept`
  or `troupe discard`, and nothing is recorded

#### Scenario: Rejecting
- **WHEN** a person runs `troupe reject p2`
- **THEN** it exits 2 with `cli.removed`, naming `reject` in its problem and its details, with the same fix

#### Scenario: The error's details
- **WHEN** `troupe approve` is refused
- **THEN** the error's code is `cli.removed` and its details are `{"command": "approve"}`

## REMOVED Requirements

### Requirement: Perform says where a worktree run works
**Reason**: Restated without gates (#898) as "Perform says where a worktree run works and what became of its work".
**Migration**: None needed.

### Requirement: Perform says a waiting run succeeded and why it exits 4
**Reason**: Restated without gates (#898) as "Perform says a landing conflict waits, and why it exits 4".
**Migration**: None needed.
