# landing-check Specification

## Purpose

Capability: `cap:gates`, `cap:cues`

troupe's built-in check at a flow's landing: when a flow ends by landing, troupe applies the whole of its work to the
working tree, all or nothing, and records the outcome as its own. A conflict waits for a person to accept or discard
the work, and every outcome reads the same in perform, status, logs and lineage.

## Requirements

### Requirement: A flow that lands applies its whole work, all or nothing
When a flow ends by landing (a step with no `next`, or an exit routed to `land`), troupe SHALL apply the work so far,
held by the path's latest worktree run, to the working tree, unstaged, all or nothing, and remove the flow's worktrees.
Mid-flow there SHALL be no check: each step is built on the work so far.

#### Scenario: A clean landing
- **WHEN** a flow `review` of `lead` then `reviewer` ends with `reviewer` exiting `done`, and its work adds
  `NOTES.md`, which applies cleanly
- **THEN** `NOTES.md` is beside the person's files, unstaged, the flow's worktrees are gone, and the performance ends
  `completed`

#### Scenario: Nothing between steps
- **WHEN** `lead` exits `done` and its next step is `reviewer`
- **THEN** `reviewer` starts on `lead`'s work, no file in the working tree changes, and nothing is checked

#### Scenario: A flow that ends otherwise
- **WHEN** a flow's step exits to `discard` or `stop`, or takes an unrouted `failed`
- **THEN** troupe doesn't check or apply the work

### Requirement: A clean landing is recorded as troupe's own
A clean landing SHALL record the landing run's acceptance, by troupe's own system actor, with the diff and the files
it changed, and the performance's end, `completed`, in one batch, after the diff applied.

#### Scenario: troupe's acceptance
- **WHEN** a flow's landing applies cleanly
- **THEN** the landing run's `Run.ChangesAccepted` has a `system` actor, names the diff and `NOTES.md`, and has no
  `role` or `holder`

### Requirement: A landing with no work ends the flow completed
When no worktree run on the path changed anything, the landing SHALL apply nothing and record nothing for it, and the
performance SHALL end `completed`.

#### Scenario: Nothing to land
- **WHEN** a flow's steps all exit `done` and none changed a file
- **THEN** no file changes, no acceptance is recorded, and the performance ends `completed`

### Requirement: A conflicting landing is recorded as the open cue
When the work doesn't apply cleanly, troupe SHALL change no file, keep the worktrees, and record
`Run.LandingConflicted` on the landing run, by its system actor, with the files whose part of the diff doesn't apply
and the role `director`. While it's open, the run's changes SHALL be `conflicted` and the performance SHALL wait.

#### Scenario: A conflict in one file
- **WHEN** a flow's work modifies `NOTES.md`, and the person has changed the same lines of `NOTES.md` since
- **THEN** no file in the theatre changes, the worktrees are still there, and the landing run's stream holds
  `Run.LandingConflicted` with files `NOTES.md` and role `director`
- **AND** `troupe status <run>` shows its changes as `conflicted: NOTES.md`

#### Scenario: Recorded once
- **WHEN** a landing run already holds `Run.LandingConflicted`
- **THEN** a second one is refused with `run.out-of-sequence`, and nothing is recorded

### Requirement: Perform says a landing conflicts and exits 4
When a flow's landing conflicts, `troupe perform` SHALL say so on standard error, naming the files and both commands
that settle it, and SHALL exit 4, as it does for anything that waits.

#### Scenario: The conflict line
- **WHEN** performance `p2`'s landing conflicts in `NOTES.md`
- **THEN** `troupe perform` writes `performance p2: the landing conflicts in NOTES.md: troupe accept p2 once it
  applies, or troupe discard p2` and exits 4

### Requirement: Status lists a landing conflict first, with its fix
`troupe status` SHALL list every open landing conflict that can be settled here among what's waiting, before the
runs, whatever the limit on runs listed: the performance, its flow, `waiting for director: the landing conflicts in`
and the files, with the fix naming `troupe accept` and `troupe discard`. Its JSON SHALL carry the files and the role.

#### Scenario: A conflict in the list
- **WHEN** performance `p2` of `review` has an open landing conflict in `NOTES.md`, and a person runs `troupe status`
- **THEN** standard output starts with `review  waiting for director: the landing conflicts in NOTES.md`, and its fix
  names `troupe accept p2` and `troupe discard p2`

#### Scenario: A conflict whose home is elsewhere
- **WHEN** a performance's landing conflicted in clone A, and a person in clone B, which pulled its events, runs
  `troupe status`
- **THEN** no landing conflict is listed for it, and the performance shows as `unfinished elsewhere`

### Requirement: Logs show a landing's outcome after the run's events
`troupe logs` SHALL show the landing's outcome after the landing run's events and notices, in the order recorded:
troupe's acceptance when clean; the conflict with its files, then the acceptance or discard that settled it, with who
settled it, in which role, and whether they held it.

#### Scenario: Logs of a conflict accepted later
- **WHEN** a performance's landing conflicted in `NOTES.md` and ada then accepted it
- **THEN** its log ends with the conflict naming `NOTES.md`, then ada's acceptance for `director`

### Requirement: Accept settles a conflicted landing once it applies
`troupe accept <performance or run>` SHALL settle an open landing conflict by applying the whole work again, all or
nothing. When it applies, it SHALL record the acceptance, by the person, and the performance SHALL end `completed`.
When it still conflicts, it SHALL be refused with `run.changes-conflict`, naming the files, change no file, record
nothing, and leave the conflict open.

#### Scenario: Accepting after fixing the conflict
- **WHEN** performance `p2`'s landing conflicted in `NOTES.md`, ada restores `NOTES.md`, and runs `troupe accept p2`
- **THEN** the work is in the working tree, unstaged, the worktrees are gone, the landing run's changes are
  `accepted`, and `p2` is `completed`

#### Scenario: Accepting while it still conflicts
- **WHEN** ada runs `troupe accept p2` and `NOTES.md` still conflicts
- **THEN** it is refused with `run.changes-conflict`, naming `NOTES.md`, no file changes, nothing is recorded, and
  `troupe status` still lists the conflict

### Requirement: Discard settles a conflicted landing
`troupe discard <performance or run>` SHALL settle an open landing conflict by removing the flow's worktrees,
changing nothing in the working tree, and recording the discard, by the person. The performance SHALL end
`rejected`.

#### Scenario: Discarding a conflicted landing
- **WHEN** performance `p2`'s landing conflicted, and ada runs `troupe discard p2`
- **THEN** the worktrees are gone, the working tree is unchanged, the landing run's changes are `discarded`, and `p2`
  is `rejected`

### Requirement: Anyone may settle a landing conflict, recorded for director
Until `director` is dropped (#900), a landing conflict SHALL be recorded for the role `director`. Anyone, a person
or an agent, SHALL be able to accept or discard it, with no `--override`. The acceptance or discard that settles it
SHALL record the role `director` and whether its actor held it by config when they settled (`holder`). No other
acceptance or discard SHALL record a role or `holder`.

#### Scenario: A holder settles it
- **WHEN** ada holds `director` and accepts performance `p2`'s conflicted landing
- **THEN** the acceptance records role `director` and `holder` true

#### Scenario: Someone who doesn't hold director settles it
- **WHEN** `director` is held by ada, and sam runs `troupe discard p2` on its conflicted landing, with no `--override`
- **THEN** the discard is recorded, with sam as its actor, role `director` and `holder` false

#### Scenario: An agent settles it
- **WHEN** `TROUPE_ACTOR` is `agent:bot`, which doesn't hold `director`, and it runs `troupe accept p2` on its
  conflicted landing, which now applies
- **THEN** the acceptance is recorded, with `agent:bot` as its actor, role `director` and `holder` false, and `p2` is
  `completed`

#### Scenario: An ordinary accept
- **WHEN** a person accepts a failed flow's held work
- **THEN** the acceptance records no role and no `holder`

### Requirement: The landing's approvals end with troupe's outcome
The acceptance that lands a flow's work SHALL carry, in its lineage's `approvals`, every exit chosen on the
performance's path, in order, then troupe's landing outcome as troupe's own entry: its system actor, role `troupe`,
no `holder`, and the outcome, `clean`, or `conflict` with the files when a person accepted after a conflict.

#### Scenario: The audition kept
- **WHEN** the audition's `approve` step is answered `keep` by ada, who holds `director`, and the landing is clean
- **THEN** the acceptance's approvals are `approve` `keep` (ada, `director`, `holder` true), then troupe's entry with
  outcome `clean`

#### Scenario: Accepted after a conflict
- **WHEN** a flow's landing conflicted in `NOTES.md` and ada accepted it once it applied
- **THEN** the acceptance's approvals end with troupe's entry, outcome `conflict` and the file `NOTES.md`, and its
  actor is ada

### Requirement: Settling a conflicted landing can be rehearsed
`troupe accept --rehearse` and `troupe discard --rehearse` on a conflicted landing SHALL make every check the command
would and say what it would do, changing no file and recording nothing.

#### Scenario: Rehearsing an accept that would apply
- **WHEN** ada runs `troupe accept p2 --rehearse` after restoring `NOTES.md`
- **THEN** it exits with the "would change" code and names `NOTES.md`, and no file or event changes

#### Scenario: Rehearsing an accept that still conflicts
- **WHEN** ada runs `troupe accept p2 --rehearse` and `NOTES.md` still conflicts
- **THEN** it is refused with `run.changes-conflict`, naming `NOTES.md`, and nothing changes

#### Scenario: Rehearsing a discard
- **WHEN** ada runs `troupe discard p2 --rehearse`
- **THEN** it names the worktrees it would remove, and no file or event changes

### Requirement: A landing conflict is settled only in its performance's home
`troupe accept` and `troupe discard` of a conflicted landing SHALL be refused with `performance.elsewhere` outside
the home of its performance (spec: performances), before the work is applied or anything is checked.

#### Scenario: Settling a pulled conflict
- **WHEN** a person runs `troupe accept p2` in a clone that pulled `p2`'s events from the clone that ran it
- **THEN** it is refused with `performance.elsewhere`, and the conflict stays open
