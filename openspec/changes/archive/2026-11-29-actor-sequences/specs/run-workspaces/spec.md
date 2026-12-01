## ADDED Requirements

### Requirement: A run's changes are shown and settled only in its performance's home
diff, accept and discard SHALL be refused with `performance.elsewhere` outside the home of the run's performance,
where its worktree and diffs aren't. Nothing ends it from there (spec: performances).

#### Scenario: Discarding a pulled run
- **WHEN** a person runs `troupe discard <run>` in a clone that pulled the run's events
- **THEN** it is refused with `performance.elsewhere`, and nothing is removed or recorded

### Requirement: Work already in the working tree is kept, not applied twice
When a run's work doesn't apply because it's already in the working tree, accept, approve and troupe's keep SHALL
record it kept without applying it again.

#### Scenario: troupe's keep applied it, then failed to record
- **WHEN** troupe's keep at a flow's last gate applied its work and then failed to record, and a person runs `troupe
  accept <performance>`
- **THEN** the acceptance is recorded, the files are unchanged, and the performance ends `completed`
