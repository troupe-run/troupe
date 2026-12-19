## ADDED Requirements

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

## MODIFIED Requirements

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

## REMOVED Requirements

### Requirement: For now, any person can answer for any role
**Reason**: troupe now checks whether the person answering a cue holds its role: a person who doesn't must give
`--override`, and an agent stays refused.
**Migration**: Approve or reject a cue for a role you don't hold with `--override`. The agent refusal is kept in "An
agent can't answer a cue", and the record of a declared role's approval in "An approval is recorded in the lineage
of the event that keeps the work".
