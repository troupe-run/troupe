## ADDED Requirements

### Requirement: A command asks git each question once
A troupe command SHALL run a given git command, with the same arguments in the same directory, at most once, unless
it asks again on purpose: inside a lock it has just taken, before and after a run to compare, in a sync that follows
a rehearsal of it, or in the adapter's own branch-and-HEAD read, which reads again only when its token may have moved
or a read was racy. An answer already read SHALL be passed to what needs it next, with no cache outliving the command.

#### Scenario: config set looks up the merge once
- **WHEN** `troupe config set` runs in a git theatre with no merge in progress
- **THEN** git is asked once whether a merge is in progress, and once for HEAD's parents

#### Scenario: approve checks its diff once
- **WHEN** `troupe approve` keeps a worktree run's work at its gate
- **THEN** git is asked once which files the diff changes and once whether it applies, and the work is applied

#### Scenario: perform asks the merge state once per sync
- **WHEN** `troupe perform` runs an actor in its own worktree
- **THEN** git is asked whether a merge is in progress twice, once for the rehearsal sync and once for the sync just
  before the run, and asks for the worktree's place in the repository once

### Requirement: The git adapter looks up a merge once for directories asked together
When merge sides are asked for several directories together, the git adapter SHALL look up the merge once for them
all, and SHALL report for them exactly what it reports for each directory asked for alone.

#### Scenario: Several directories at once
- **WHEN** merge sides are asked for `.troupe/actors`, `.troupe/runtimes` and `.troupe/flows` together, during a merge
  that left a path unmerged in one and merged a path cleanly in another
- **THEN** the git adapter reports both paths as it would for each directory alone, and looks up the merge once

## MODIFIED Requirements

### Requirement: The VCS port reports a path's merge sides
The VCS port SHALL report, for theatre-relative paths under one or more directories asked for together, each one git
left unmerged or merged cleanly in the merge in progress or in HEAD's merge commit: each side's bytes (none for a side
without the file), the bytes the merge gave, and whether it was conflicted or clean. A path in no merge SHALL be left
out. An adapter with no merges SHALL report none.

#### Scenario: The plain filesystem adapter
- **WHEN** merge sides are asked for from the plain filesystem adapter
- **THEN** it reports none

### Requirement: The git adapter applies a diff only when all of it applies
The git adapter SHALL apply a diff to the theatre's working tree only when every file applies cleanly, given the check
its caller has just made of that diff, without checking it again. When that check failed, it SHALL refuse, naming the
files that don't apply. When the working tree changed after the check so the diff no longer applies, git's apply SHALL
refuse it whole. Either way it SHALL leave every file as it was.

#### Scenario: One file of two conflicts
- **WHEN** a diff changes `a.txt` and `b.txt`, and `b.txt` has changed in the theatre on the same lines
- **THEN** applying is refused, naming `b.txt`, and `a.txt` is unchanged too

#### Scenario: The theatre changed after the check
- **WHEN** a diff's check passed, and then a file it changes is changed in the theatre on the same lines
- **THEN** applying is refused, and every file is as it was
