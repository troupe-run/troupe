## MODIFIED Requirements

### Requirement: The git adapter's worktrees are registered with git and leave its refs alone
The git adapter SHALL make each worktree with `git worktree`, detached at the commit asked for, creating no branch and
moving no ref, unless asked for a new branch. Removing it SHALL remove its directory and its registration, and SHALL
succeed when the directory was already deleted by hand. A directory it can't delete SHALL be refused with
`workspace.not-removed`, naming the directory and the operating system's reason, every time it's tried.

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
exists; commit a worktree's files; resolve any revision naming a commit to it; say whether one commit descends from
another and how many commits lie between; and capture the diff between two commits as a worktree's is captured. An
adapter that can't make worktrees SHALL refuse each with `vcs.worktrees-unsupported`.

#### Scenario: Descent
- **WHEN** the commit `c2` is made on top of `c1`
- **THEN** the port says `c2` descends from `c1`, with 1 commit between, and that `c1` doesn't descend from `c2`

#### Scenario: A theatre in a subdirectory
- **WHEN** the theatre is `app/` in its repository, and the person's commit changes `lib/x.py` and `app/a.txt`
- **THEN** the diff between the two commits holds both, with `app/.troupe` left out

#### Scenario: The plain filesystem adapter
- **WHEN** a branch worktree is asked for from the plain filesystem adapter
- **THEN** it is refused with `vcs.worktrees-unsupported`, naming the adapter

### Requirement: The VCS port commits a worktree as the person running troupe
The VCS port SHALL commit a person step's worktree as the person running troupe would commit it, with their identity,
their signing configuration and their hooks, overriding none, and SHALL make no commit when nothing differs from the
worktree's branch. Git SHALL get the person's whole environment but the repository-location variables for this
commit. A hook or signing that fails SHALL refuse the commit, leaving the branch where it was.

#### Scenario: The person's identity
- **WHEN** git is configured with `user.name` Ada and `user.email` `ada@example.com`, and the port commits a worktree
- **THEN** the commit's author and committer are `Ada <ada@example.com>`

#### Scenario: A failing hook
- **WHEN** the repository's `pre-commit` hook exits 1
- **THEN** the commit is refused with `vcs.failed`, with the hook's output, and the branch is where it was

#### Scenario: Nothing to commit
- **WHEN** troupe commits a person step's worktree in which nothing differs from its branch
- **THEN** no commit is made, no hook runs, and the branch stays where it was

#### Scenario: The person's environment
- **WHEN** the person's environment has `LINT_TOKEN` set and `GIT_DIR` pointing elsewhere
- **THEN** the hook sees `LINT_TOKEN`, and git commits in the worktree, not where `GIT_DIR` pointed

#### Scenario: An unchanged tracked hook runs
- **WHEN** the repository tracks its hooks under `core.hooksPath` and the worktree doesn't change them
- **THEN** the port names no changed hook, and the hook runs on the commit

### Requirement: The VCS port names hook files a worktree changes
The VCS port SHALL name each file differing from a worktree's HEAD that git would run as a hook: under `.husky/`, or
under the hooks directory git resolves for the repository when it lies inside the worktree.

#### Scenario: A changed tracked hook
- **WHEN** the worktree changes `.githooks/pre-commit` and adds `.githooks/post-merge`, with `core.hooksPath` set to
  `.githooks`
- **THEN** the port names both

#### Scenario: A husky hook
- **WHEN** the worktree changes `.husky/pre-commit`
- **THEN** the port names it

#### Scenario: Not a hooks directory
- **WHEN** the worktree changes `hooks/pre-commit`, which git doesn't run as a hook
- **THEN** the port names nothing

### Requirement: The VCS port deletes a branch only at the tip it expects
The VCS port SHALL delete a branch only when its tip is the commit given and no worktree or checkout has it checked
out, and otherwise SHALL leave it and say why: its tip, and each worktree or checkout that has it checked out. A
branch that doesn't exist SHALL be nothing to delete.

#### Scenario: A branch that moved
- **WHEN** the port is asked to delete `troupe/<performance>/review-1` at `c1`, and its tip is `c2`
- **THEN** the branch is kept, and the port says its tip isn't `c1`

#### Scenario: A branch checked out
- **WHEN** the branch is checked out in another worktree
- **THEN** the branch is kept, and the port names the worktree
