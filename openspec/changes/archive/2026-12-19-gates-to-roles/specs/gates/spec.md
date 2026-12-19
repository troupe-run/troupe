## REMOVED Requirements

### Requirement: Reaching director raises a cue
**Reason**: A gate now reaches any role its approvers name, not only `director`. Replaced by "Reaching a role other
than troupe raises a cue", which keeps both scenarios' behaviour for `director` and adds it for a declared role.
**Migration**: None: a cue for `director` is raised, recorded and shown as before.

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Whoever runs troupe holds director
Until config says who holds a role, `director` SHALL be held by any person whose identity resolves in the theatre,
and any such person SHALL be able to approve or reject a cue for any role, the answer recording the cue's role as the
role acted in. An answer from an identity whose kind is `agent` SHALL be refused with `gate.not-a-holder`, naming the
cue's role and saying that for now only a person answers a cue, and nothing SHALL be recorded.

#### Scenario: Another person on the same clone
- **WHEN** ada performs a run with approvers `[director]`, and bob approves its cue on the same clone
- **THEN** the approval names bob, in role `director`

#### Scenario: An agent identity
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe approve <run>` is run
- **THEN** it is refused with `gate.not-a-holder`, and the cue stays open

#### Scenario: Approving a declared role's cue
- **WHEN** a run waits for `qa`, and a person whose identity resolves to `ada@example.com` runs
  `troupe approve <run> --reason "fine"`
- **THEN** the run's acceptance has actor `human` `ada@example.com`, and its `approvals` hold one entry with that
  actor and role `qa`
- **AND** `troupe status <run>` shows ada's approval as `qa`

#### Scenario: Rejecting a declared role's cue
- **WHEN** a run waits for `qa`, and a person runs `troupe reject <run> --reason "wrong file"`
- **THEN** the rejection's lineage names the person and records role `qa`

#### Scenario: An agent answering a declared role's cue
- **WHEN** a run waits for `qa`, `TROUPE_ACTOR` is `agent:bot`, and `troupe reject <run>` is run
- **THEN** it is refused with `gate.not-a-holder`, naming `qa`, and the cue stays open
