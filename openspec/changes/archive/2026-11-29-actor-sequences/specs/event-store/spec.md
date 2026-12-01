## MODIFIED Requirements

### Requirement: Event IDs are content hashes that ignore lineage
Each event SHALL be identified by a hash of what it changed: its stream, version, type, parents, chain parents and
payload. The hash SHALL leave out the event's wall time and all of its lineage.

#### Scenario: Two clones make the same change
- **WHEN** two clones each record an event with the same stream, version, type, parents, chain parents and payload,
  with different actors, times and branches
- **THEN** both events have the same ID

#### Scenario: Different content gives a different ID
- **WHEN** two events differ only in their payload
- **THEN** their IDs differ

#### Scenario: The same event arriving twice is one event
- **WHEN** a merge brings in an event whose ID is already present
- **THEN** reads return that event once
- **AND** both recordings' lineage remain readable

## ADDED Requirements

### Requirement: Each performance's events form one chain
Every event whose lineage names a performance SHALL name as its chain parents the performance's chain heads when it's
recorded, read under the write lock, or, after the first in its batch, the event before it. A performance whose
chain has ever forked SHALL be reported as split; a merge that only carried events forward SHALL NOT split it.

#### Scenario: Two branches carry a performance on differently
- **WHEN** two branches each record something for one performance after a common point, on any of its streams, and
  are merged
- **THEN** the store reports the performance split

#### Scenario: Carried forward
- **WHEN** a branch's events reach another by a fast-forward, a cherry-pick or a rebase, or both make the same
  decision
- **THEN** the performance isn't split

#### Scenario: Its earlier events are on another branch
- **WHEN** some of a performance's events, or a stream's later versions, aren't visible on this branch (uncommitted
  on a branch switched away from, committed on another branch and not merged, or stashed), and troupe records an
  event that would follow them, such as a perform holding its run across a switch
- **THEN** it is refused with `events.history-not-here`, nothing is recorded, and no file is changed and no worktree
  removed first: naming the segment and its branch,
  and saying to commit it here (if its branch is gone) or switch back, when the segment is in the working tree;
  otherwise naming the stream's visible and next versions and saying the versions between aren't here

#### Scenario: A cherry-pick without a chain parent
- **WHEN** an event of a performance arrives without the event it names as its chain parent, as a partial cherry-pick
  brings it, and troupe records the performance's next event
- **THEN** it is refused with `events.missing-parent`, as for a stream's missing parent, and no file is changed and no
  worktree removed first

### Requirement: An older record format is refused
A line in record format 1, from before chains, SHALL be refused with `events.unknown-format`, naming the format and
the fix: start a new history, which drops config's history too, with `git rm -r .troupe/events` committed on each
branch that has them. There SHALL be no migration before 1.0.

#### Scenario: A segment from an older troupe
- **WHEN** a theatre's events include a line in record format 1
- **THEN** reading them is refused with `events.unknown-format`, saying it was written before chains
