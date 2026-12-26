## ADDED Requirements

### Requirement: A person step's worktree is on its branch
A person step's worktree SHALL be made on the step's own branch (spec: person-steps), not detached, at the commit
holding the work so far, under `.troupe/local/worktrees/<run id>` as any run's, and the run's start SHALL record the
branch and that commit. Its changes SHALL be the diff from that commit to the commit `troupe done` names.

#### Scenario: Where the person works
- **WHEN** a flow reaches the person step `review`
- **THEN** `troupe status <run>` names the worktree's path and its branch, and `git -C <path> branch --show-current`
  prints the branch

### Requirement: Removing a person step's worktree deletes its branch when it's safe
Every path that removes a run's worktree when its changes settle SHALL, for a person step, then delete its branch,
unless it's checked out somewhere else or its tip isn't the commit `troupe done` took, or the step's start for a step
not yet done; then it SHALL keep it and send `step.branch-kept`. A branch already gone SHALL be nothing to do.

#### Scenario: Discarding a waiting person step
- **WHEN** a person discards a performance waiting at a person step
- **THEN** the step's worktree is removed and its branch deleted

#### Scenario: A branch deleted by hand
- **WHEN** a person deleted the step's branch with `git branch -D` before the work landed
- **THEN** the landing removes the worktree and succeeds, with no notice about the branch
