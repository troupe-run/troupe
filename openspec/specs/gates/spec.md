# gates Specification

## Purpose
Capability: `cap:gates`, `cap:cues`

Decides whether a worktree run's work is kept. Each run passes a gate when it ends, and its actor's approvers are
tried in order: troupe keeps clean work by itself, and a role it can't act for gets a cue that a person answers with
approve or reject. Every step is recorded with lineage.

## Requirements

### Requirement: A worktree run that succeeds with changes passes a gate
When a worktree run ends `succeeded` with a captured diff, troupe SHALL take it through a gate before anything else
can settle its changes. A run that ends any other way, a run whose changes are `none` or `uncaptured`, and a run
whose workspace is `theatre`, SHALL reach no gate, and its changes SHALL be settled as they are without gates.

#### Scenario: A succeeded run with changes
- **WHEN** a worktree run changes `src/a.txt` and ends `succeeded`
- **THEN** its approvers are tried in order, starting with the first

#### Scenario: A failed run with changes
- **WHEN** a worktree run writes `out/partial.txt` and ends `failed`
- **THEN** no gate is reached, its changes are `pending`, and `troupe accept` or `troupe discard` settles them

#### Scenario: A run that changed nothing
- **WHEN** a worktree run ends `succeeded` and changed no file
- **THEN** no gate is reached, and its changes are `none`

### Requirement: Approvers are tried in order
A gate SHALL try the run's approvers in the order they're listed. Each SHALL either answer, approving or rejecting
the work, or pass the gate to the next approver when it can't act. A gate SHALL stop at the first answer.

#### Scenario: The default list on a clean run
- **WHEN** a run's approvers are `[troupe, director]` and its diff applies cleanly to the working tree
- **THEN** `troupe` approves, the changes are kept, and no cue is raised

#### Scenario: The default list on a conflict
- **WHEN** a run's approvers are `[troupe, director]` and `src/a.txt` in the working tree conflicts with its diff
- **THEN** `troupe` passes the gate to `director`, and a cue is raised for `director`

#### Scenario: A person first
- **WHEN** a run's approvers are `[director]`
- **THEN** troupe doesn't try the diff, and a cue is raised for `director`

### Requirement: troupe approves clean changes by itself
The built-in approver `troupe` SHALL approve when the run's diff applies cleanly to the working tree, keeping the
changes as an accept does: applied unstaged, all or nothing, and the worktree removed. It SHALL never reject. When
the diff doesn't apply cleanly, it SHALL change no file and pass.

#### Scenario: Kept by troupe
- **WHEN** a run with approvers `[troupe, director]` modified `src/a.txt` and added `out/hello.txt`, and both apply
- **THEN** the theatre's `src/a.txt` and `out/hello.txt` are as the run left them, unstaged, and the worktree is gone
- **AND** the run's changes are `accepted`

#### Scenario: troupe can't keep them
- **WHEN** the run's diff doesn't apply cleanly to `src/a.txt`
- **THEN** no file in the theatre changes, and the worktree is still there

### Requirement: An approval is recorded in the lineage of the event that keeps the work
The event that lets a run's work through its gate SHALL carry the approval: the run's acceptance when the gate keeps
the work, or `Run.ChangesApproved` when it lets a flow's step go on. Its lineage's `approvals` SHALL hold one approval
naming the approver's actor, the role it approved in, whether the actor held that role (`holder`), and when. An
approval by `troupe` SHALL name the system actor, the role `troupe` and `holder` true.

#### Scenario: troupe's approval
- **WHEN** `troupe` keeps a run's changes
- **THEN** the run's acceptance has a `system` actor, and `approvals` holds one entry with that actor, role `troupe`
  and `holder` true

#### Scenario: A person's approval
- **WHEN** a person whose identity resolves to `ada@example.com` approves a run's cue with `--reason "fine"`
- **THEN** the run's acceptance has actor `human` `ada@example.com`, reason `fine`, and `approvals` holding one
  entry with that actor, role `director` and `holder` true

#### Scenario: Letting a step go on
- **WHEN** `troupe` approves a flow's first step of two
- **THEN** the step's run records `Run.ChangesApproved`, and its `approvals` holds troupe's, in role `troupe`

#### Scenario: Approving a declared role's cue
- **WHEN** a run waits for `qa`, and a person whose identity resolves to `ada@example.com`, who holds `qa`, runs
  `troupe approve <run> --reason "fine"`
- **THEN** the run's acceptance has actor `human` `ada@example.com`, and its `approvals` hold one entry with that
  actor, role `qa` and `holder` true
- **AND** `troupe status <run>` shows ada's approval as `qa`

### Requirement: A pass is recorded with its reason
When an approver passes a gate, troupe SHALL record the pass on the run's stream, naming the approver that passed,
why (for `troupe`, `conflict` and the files that don't apply), and the approver the gate goes to next.

#### Scenario: A pass on a conflict
- **WHEN** `troupe` can't apply a run's diff because of `src/a.txt`
- **THEN** the run's stream holds a pass from `troupe` to `director`, with reason `conflict` and the file
  `src/a.txt`

### Requirement: Approving a cue keeps the work
`approve` SHALL answer a run's open cue at the last step of its performance by keeping the performance's changes as an
accept does, recorded with the approval, and at an earlier step by letting the work go on (spec: flows). When the
diff doesn't apply cleanly, it SHALL be refused with `run.changes-conflict`, naming the files, and the cue SHALL stay
open. It SHALL take a reason and `rehearse`.

#### Scenario: Approving after fixing a conflict
- **WHEN** a run's cue came from a conflict in `src/a.txt`, the person restores `src/a.txt`, and runs
  `troupe approve <run> --reason "fine"`
- **THEN** the run's changes are in the working tree, the worktree is gone, and the run's changes are `accepted`

#### Scenario: Approving while it still conflicts
- **WHEN** a person approves a run whose diff still doesn't apply to `src/a.txt`
- **THEN** it is refused with `run.changes-conflict`, naming `src/a.txt`, no file changes, and the cue stays open

#### Scenario: Rehearsing an approve
- **WHEN** a person runs `troupe approve <run> --rehearse` and the diff applies cleanly
- **THEN** it names the files it would change, and no file or event changes

### Requirement: Rejecting a cue removes the worktree
`reject` SHALL answer a run's open cue by removing its worktree as a discard does, changing nothing in the working
tree, and recording the rejection with who rejected it, in which role, whether they held it (`holder`), and the
reason. The run's changes SHALL then be `rejected`. It SHALL take a reason, `rehearse` and `override`.

#### Scenario: Rejecting
- **WHEN** a person runs `troupe reject <run> --reason "wrong file"`
- **THEN** the run's worktree is gone, the working tree is unchanged, and the run's changes are `rejected`
- **AND** the rejection's lineage names the person and reason `wrong file`, and it records role `director` and
  `holder` true

#### Scenario: Rehearsing a reject
- **WHEN** a person runs `troupe reject <run> --rehearse`
- **THEN** it names the worktree it would remove, and no file or event changes

#### Scenario: Rejecting a declared role's cue as an override
- **WHEN** `sam` holds `qa`, a run waits for `qa`, and ada runs `troupe reject <run> --reason "wrong file" --override`
- **THEN** the rejection's lineage names ada, and it records role `qa` and `holder` false

### Requirement: A cue is answered once
A second answer to a cue SHALL be refused with `run.changes-settled`, naming what was done and when. Answering a run
with no open cue SHALL be refused with `gate.no-cue`, saying what state its changes are in and, when they're
`pending`, naming `troupe accept` and `troupe discard`.

#### Scenario: Two approves at once
- **WHEN** two `approve`s of the same run start at the same time
- **THEN** one keeps the changes, and the other is refused with `run.changes-settled`

#### Scenario: Approving a run that never reached a gate
- **WHEN** a person approves a run that ended `failed` with changes
- **THEN** it is refused with `gate.no-cue`, naming `troupe accept` and `troupe discard`

#### Scenario: Approving a run troupe already kept
- **WHEN** a person approves a run whose changes `troupe` kept
- **THEN** it is refused with `run.changes-settled`, naming the acceptance and when

### Requirement: A worktree run's start records its approvers and where they came from
A worktree run's start SHALL record its approvers, in order, with their source: `actor` when the actor sets them, or
`default` when they're the built-in default. A run whose workspace is `theatre` SHALL record no approvers.

#### Scenario: An actor that sets none
- **WHEN** a worktree actor with no `approvers` is performed
- **THEN** its run's start records approvers `troupe`, `director`, with source `default`

#### Scenario: An actor that sets them
- **WHEN** a worktree actor with approvers `[director]` is performed
- **THEN** its run's start records approvers `director`, with source `actor`

#### Scenario: A run in place
- **WHEN** an actor whose workspace is `theatre` is performed
- **THEN** its run's start has no approvers

#### Scenario: A rehearsal shows them
- **WHEN** a person runs `troupe perform tester --rehearse` for a worktree actor with no `approvers`
- **THEN** it shows approvers `troupe, director` with source `default`, and nothing is recorded

### Requirement: A run's summary shows its gate
A worktree run's summary SHALL show its approvers with their source, and, once it has passed a gate, each step in
order: a pass with the approver, its reason and files, a cue with the role it's for and when it was raised, and the
answer with who gave it, in which role, the reason and when. An answer from someone who didn't hold the role SHALL
be shown as an override: for the role, as an override.

#### Scenario: A run kept by troupe
- **WHEN** a person runs `status <run>` for a run `troupe` kept
- **THEN** it shows approvers `troupe, director (default)`, and that `troupe` approved it, and when

#### Scenario: A run approved by a person after a pass
- **WHEN** a person runs `status <run>` for a run `troupe` passed on a conflict in `src/a.txt` and ada then approved
- **THEN** it shows the pass with `src/a.txt`, the cue for `director`, and ada's approval as `director` with the
  reason ada gave

#### Scenario: A run approved as an override
- **WHEN** `sam` holds `qa`, and ada, whose email `ada` lists, approved a run's cue for `qa` with `--override`
- **THEN** `status <run>` shows `approved by ada@example.com (person ada) for qa, as an override`, with when and the
  reason ada gave, and `logs <run>` shows the same line after the run's events

### Requirement: Status lists every open cue
`status` without a run SHALL list every run with an open cue that can be answered here, whatever the limit on runs
listed, each with its actor, the role the cue is for and when it was raised, before the runs. A cue of a performance
whose home is elsewhere SHALL NOT be listed: only its home answers it. When no cue is open, it SHALL list none.

#### Scenario: A waiting run beyond the limit
- **WHEN** a run waiting for `director` is older than the last 20 runs, and a person runs `troupe status`
- **THEN** the run is listed among the open cues, with its actor, `director` and when its cue was raised

#### Scenario: Nothing waiting
- **WHEN** no run has an open cue
- **THEN** `troupe status` lists no open cues

#### Scenario: A cue whose home is elsewhere
- **WHEN** a flow waits at its gate in clone A, and a person in clone B, which pulled its events, runs `troupe status`
- **THEN** no open cue is listed for it, and the flow shows as `unfinished elsewhere`

### Requirement: Logs show a run's gate after its events
`logs` SHALL return a run's gate steps after its events and notices, in the order they were recorded: a pass, a cue,
and the answer that kept or rejected the work, each with the time it was recorded. Following SHALL stop at the run's
end, as it does today, so a gate's steps are shown by the next `logs` or `status`.

#### Scenario: Logs of a run that waited
- **WHEN** a person asks for the logs of a run whose cue ada approved
- **THEN** the log ends with the cue for `director` and ada's approval, after the run's result

### Requirement: Approve and reject commands
The CLI SHALL offer `troupe approve <run>` and `troupe reject <run>`, each calling the core through the client
protocol, naming the run by id or unique prefix, and taking `--reason`, `--rehearse` and `--override`. Each SHALL
write what it did to standard output: the files it kept, or the worktree it removed.

#### Scenario: Approve
- **WHEN** a person runs `troupe approve <run> --reason "fine"` on a run waiting for `director`
- **THEN** it exits 0, the run's changes are in the working tree, and standard output names the run and the files

#### Scenario: Reject
- **WHEN** a person runs `troupe reject <run> --reason "wrong file"` on a run waiting for `director`
- **THEN** it exits 0, and standard output names the run and the worktree it removed

#### Scenario: Rehearsing an approve
- **WHEN** a person runs `troupe approve <run> --rehearse` and the diff applies cleanly
- **THEN** it exits with the "would change" code and names the files it would change, and nothing changes

### Requirement: Status shows open cues and a run's gate
`troupe status` SHALL show the open cues before the runs, one line each with the run, its actor, the role and when the
cue was raised. `troupe status <run>` SHALL show the run's approvers with their source and its gate's steps, and the
run list SHALL show a waiting run's changes as `waiting` with the role.

#### Scenario: An open cue in the list
- **WHEN** a run of `writer` waits for `director`, and a person runs `troupe status`
- **THEN** standard output starts with a line naming the run, `writer`, `director` and when the cue was raised

#### Scenario: A run's approvers
- **WHEN** a person runs `troupe status <run>` for a run of an actor with no approvers set
- **THEN** it shows `approvers: troupe, director (default)`

### Requirement: A cue is answered only in its performance's home
approve and reject SHALL be refused with `performance.elsewhere` outside the home of the run's performance (spec:
performances, "A performance is answered and settled only in its home"), before the cue's state or the person's role
is checked.

#### Scenario: Answering a pulled cue
- **WHEN** a person runs `troupe reject <run>` in a clone that pulled the run's events from the clone that ran it
- **THEN** it is refused with `performance.elsewhere`, and the run's cue stays open

### Requirement: Reaching a role other than troupe raises a cue
When a gate reaches an approver other than `troupe`, troupe SHALL record a cue on the run's stream, addressed to that
approver's role, with a brief: the actor, the run's outcome, how many files were added, modified and deleted, the
diff's reference, and why it came (first in the list, or passed from an approver, with the pass's reason). The run's
changes SHALL be `waiting` for that role while the cue is open. Whether anyone holds the role SHALL NOT matter.

#### Scenario: A cue after a pass
- **WHEN** `troupe` passes a run's gate to `director` on a conflict in `src/a.txt`
- **THEN** the run's stream holds a cue for `director`, whose brief names the actor, `succeeded`, the counts of files
  changed, the diff's reference, and the pass from `troupe` with `src/a.txt`
- **AND** `status <run>` shows its changes as `waiting` for `director`

#### Scenario: A cue first in the list
- **WHEN** a run with approvers `[director]` ends `succeeded` with changes
- **THEN** its cue is recorded with the run's end, so no `perform` that stops after the end leaves it unasked

#### Scenario: A conflict passed to a declared role
- **WHEN** config declares `qa`, a run's approvers are `[troupe, qa]`, and its diff conflicts with `src/a.txt`
- **THEN** the run's stream holds a pass from `troupe` to `qa`, with reason `conflict` and `src/a.txt`, and a cue
  for `qa`
- **AND** `status <run>` shows its changes as `waiting` for `qa`, and `troupe status` lists the open cue for `qa`

#### Scenario: A declared role first in the list
- **WHEN** config declares `qa`, nobody holds it, and a run with approvers `[qa]` ends `succeeded` with changes
- **THEN** troupe doesn't try the diff, and a cue for `qa` is recorded with the run's end

#### Scenario: Clean work with a declared role after troupe
- **WHEN** a run's approvers are `[troupe, qa]` and its diff applies cleanly
- **THEN** `troupe` approves, the changes are kept, and no cue is raised

### Requirement: Answering a cue for a role you don't hold needs --override
A person whose identity doesn't hold a cue's role (spec: people), an unmatched identity included, SHALL be refused
with `gate.not-held` by `approve` and `reject` unless they give `--override`, recording nothing. The refusal SHALL
name the run, the role and its holders, or say nobody holds it, and its fix SHALL name `--override`. With
`--override`, the answer SHALL be recorded. `--rehearse` SHALL make the same check.

#### Scenario: Approving for a role you don't hold
- **WHEN** `sam` holds `qa`, run 01JD9… waits for `qa`, and ada runs `troupe approve 01JD9 --reason "fine"`
- **THEN** it is refused with `gate.not-held`: "run 01JD9… is for qa (held by sam); you don't hold qa", its fix naming
  `--override` to approve anyway, and the cue stays open

#### Scenario: Approving anyway
- **WHEN** `sam` holds `qa`, a run waits for `qa`, and ada runs `troupe approve <run> --reason "fine" --override`
- **THEN** the run's changes are kept, and its acceptance's approval names ada in role `qa`, `holder` false

#### Scenario: Rejecting for a role nobody holds
- **WHEN** a run waits for `qa`, which nobody holds, and a person runs `troupe reject <run> --reason "wrong"`
- **THEN** it is refused with `gate.not-held`, saying nobody holds qa, its fix naming `--override` to reject anyway,
  and the cue stays open

#### Scenario: A holder approving
- **WHEN** `sam` holds `qa`, a run waits for `qa`, and sam runs `troupe approve <run> --reason "fine"`
- **THEN** the run's changes are kept, and the approval names sam in role `qa`, `holder` true

#### Scenario: No people configured
- **WHEN** config declares no people, a run waits for `director`, and a person approves it without `--override`
- **THEN** the run's changes are kept, and the approval records `holder` true

#### Scenario: A step before a flow's last
- **WHEN** `sam` holds `qa`, a flow's first step of two waits for `qa`, and ada approves it without `--override`
- **THEN** it is refused with `gate.not-held`, and the flow doesn't carry on

#### Scenario: Rehearsing an approve for a role you don't hold
- **WHEN** `sam` holds `qa`, a run waits for `qa`, and ada runs `troupe approve <run> --rehearse`
- **THEN** it is refused with `gate.not-held`, and no file or event changes

### Requirement: An agent can't answer a cue
An answer to a cue from an identity whose kind is `agent` SHALL be refused with `gate.not-a-holder`, naming the cue's
role and saying that, for now, only a person can answer for a role, with or without `--override`, and nothing SHALL
be recorded.

#### Scenario: An agent identity
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe approve <run>` is run
- **THEN** it is refused with `gate.not-a-holder`, saying only a person can answer for a role for now, and the cue
  stays open

#### Scenario: An agent answering a declared role's cue with --override
- **WHEN** a run waits for `qa`, `TROUPE_ACTOR` is `agent:bot`, and `troupe reject <run> --override` is run
- **THEN** it is refused with `gate.not-a-holder`, naming `qa`, and the cue stays open
