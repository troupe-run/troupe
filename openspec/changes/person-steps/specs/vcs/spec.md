## MODIFIED Requirements

### Requirement: The git adapter's worktrees are registered with git and leave its refs alone
The git adapter SHALL make each worktree with `git worktree`, detached at the commit asked for, creating no branch and
moving no ref, unless asked for a new branch. Removing it SHALL remove its directory and its registration, and SHALL
succeed when the directory was already deleted by hand. A directory it can't delete SHALL be refused with `workspace.not-removed`,
naming the directory and the operating system's reason, every time it's tried.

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

## ADDED Requirements

### Requirement: A branch worktree makes exactly its branch
The git adapter SHALL make a worktree asked for on a new branch with `git worktree`, creating exactly that branch at
the commit asked for and moving no other ref.

#### Scenario: A person step's branch
- **WHEN** the git adapter makes a worktree on the new branch `troupe/<performance>/review-1`
- **THEN** `git branch --list` shows that branch added and nothing else changed

### Requirement: The VCS port can make and read a person step's branch
The VCS port SHALL offer what a person step needs: make a worktree on a new branch at a commit, refused when the branch
exists; commit a worktree's files as troupe's own commit; resolve a sha or branch to a commit; say whether one commit
descends from another and how many commits lie between; capture the diff between two commits as a worktree's is
captured; and say where a branch is checked out. An adapter that can't make worktrees SHALL refuse each with
`vcs.worktrees-unsupported`.

#### Scenario: Descent
- **WHEN** the commit `c2` is made on top of `c1`
- **THEN** the port says `c2` descends from `c1`, with 1 commit between, and that `c1` doesn't descend from `c2`

#### Scenario: The plain filesystem adapter
- **WHEN** a branch worktree is asked for from the plain filesystem adapter
- **THEN** it is refused with `vcs.worktrees-unsupported`, naming the adapter

### Requirement: The VCS port deletes a branch only at the tip it expects
The VCS port SHALL delete a branch only when its tip is the commit given and no worktree or checkout has it checked
out, and otherwise SHALL leave it and say why. A branch that doesn't exist SHALL be nothing to delete.

#### Scenario: A branch that moved
- **WHEN** the port is asked to delete `troupe/<performance>/review-1` at `c1`, and its tip is `c2`
- **THEN** the branch is kept, and the port says its tip isn't `c1`

#### Scenario: A branch checked out
- **WHEN** the branch is checked out in another worktree
- **THEN** the branch is kept, and the port names the worktree
