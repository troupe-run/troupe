# Spec Delta

## MODIFIED Requirements

### Requirement: The git adapter's worktrees are registered with git and leave its refs alone
The git adapter SHALL make each worktree with `git worktree`, detached at the commit asked for, creating no branch and
moving no ref. Removing it SHALL remove its directory and its registration, and SHALL succeed when the directory was
already deleted by hand. A directory it can't delete SHALL be refused with `workspace.not-removed`, naming the
directory and the operating system's reason, every time it's tried.

#### Scenario: No branch is made
- **WHEN** the git adapter makes a worktree and then removes it
- **THEN** `git branch --list` and `git worktree list` show what they showed before

#### Scenario: A worktree deleted by hand
- **WHEN** a run's worktree directory was deleted by hand and the worktree is then removed
- **THEN** removal succeeds and git no longer lists the worktree

#### Scenario: A worktree directory that can't be deleted
- **WHEN** a run's worktree holds a directory the operating system won't let troupe delete, and the worktree is removed
  twice
- **THEN** both removals are refused with `workspace.not-removed`, its details holding the worktree's directory and
  the operating system's reason and no git command or exit status, and its fix says to close the program, delete the
  directory and run `git worktree prune`
