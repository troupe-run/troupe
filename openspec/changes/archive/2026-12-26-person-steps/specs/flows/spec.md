## ADDED Requirements

### Requirement: A flow's rehearsal names a person step's holders
A flow's rehearsal SHALL show a person step's performer as a role done by a person who holds it, naming its holders
(or that, with no people configured, anyone may do it), its deadline when it has a `timeout`, and its exits, and SHALL
show no runner, stage, effects or workspace for it.

#### Scenario: Rehearsing a flow with a person step
- **WHEN** a person rehearses `publish`, whose `review` step names the role `editor`, held by ada and sam, with
  `timeout: 1d` and `next: {approve: land, amend: write}`
- **THEN** it shows `review`'s performer `editor (done by a person who holds it: ada, sam)`, `timeout 1d`, and its
  exits `approve → land`, `amend → write`, `failed → ends failed` and `timeout → ends timed-out`, and nothing is
  recorded

### Requirement: A person step's message is the next step's brief
The step after a person step SHALL be told, as the step before's brief, who did it and as which role, the exit they
took, the files their commit changed, and their `--message` in full. The person step's own history SHALL hold the
same.

#### Scenario: Writing again after an amend
- **WHEN** sam does `review` with `--exit amend --message "The intro is too long"` and `write` runs again
- **THEN** `write`'s direction holds, as the step before's brief, that sam did `review` as `editor`, exit `amend`, no
  files changed, and "The intro is too long"

### Requirement: An agent step after a person step builds on the person's commit
A step after a person step SHALL be built on the work so far including the person's commit, as it is on an agent's
work.

#### Scenario: An agent after a person's change
- **WHEN** sam's `review` commit changes `post.md` and exits to `polish`, an agent step
- **THEN** `polish`'s worktree holds `post.md` as sam committed it
