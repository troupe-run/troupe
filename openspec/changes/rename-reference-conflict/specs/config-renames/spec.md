## MODIFIED Requirements

### Requirement: Renames that can't both hold are a conflict
Two lines renaming one entity to different names, one renaming an entity while the other removes it, or one renaming
an entity onto a name the other made SHALL be a conflict between the changes, shown and resolved like any other. So
SHALL one line renaming an entity while the other names it by its old name, where the merged config would name
something it doesn't have.

#### Scenario: Two renames
- **WHEN** one branch renames `tester` to `qa`, another renames it to `reviewer`, and they are merged
- **THEN** the two changes are in conflict on `actors.tester`, and config shows `tester` under its name from before
  the split

#### Scenario: The same rename on both branches
- **WHEN** two branches each rename `tester` to `qa`, and they are merged
- **THEN** config has `qa`, with no conflict

#### Scenario: A rename and a removal
- **WHEN** one branch renames `tester` to `qa`, another removes `tester`, and they are merged
- **THEN** the two changes are in conflict

#### Scenario: A rename onto a name made on another branch
- **WHEN** one branch renames `tester` to `qa`, another makes a new actor `qa`, and they are merged
- **THEN** the rename and the changes that made the other `qa` are in conflict on `actors.qa`

#### Scenario: A rename and a reference to the old name
- **WHEN** one branch renames `tester` to `author`, another adds a flow `review` whose step names `tester`, and they
  are merged, in either order
- **THEN** the rename and the change that made `review` are in conflict on `flows.review`, for the rule the step
  breaks

#### Scenario: A rename onto a name a flow takes on another branch
- **WHEN** one branch renames the actor `tester` to `author`, another adds a flow `author`, and they are merged
- **THEN** the rename and the change that made the flow are in conflict on `flows.author`

#### Scenario: A rename with a change elsewhere
- **WHEN** one branch renames `tester` to `author`, another sets `tester`'s character and adds a flow naming
  `reviewer`, and they are merged
- **THEN** config has `author` with that character, and no conflict

#### Scenario: A rename left out falls back to what its history says
- **WHEN** a rename onto a name made on another branch is left out, and the entity's earlier history holds a rename
  and a removal from two branches
- **THEN** the entity falls back to the name that history works out (here, its name from before them), and config
  is the same whatever order the events are read in

#### Scenario: Resolving two renames with a rename
- **WHEN** config has the conflict of two renames of `tester`, and a person runs `troupe config mv actors.tester
  actors.qa`
- **THEN** the change is recorded, and config has `qa` and no conflict
