## ADDED Requirements

### Requirement: The VCS port says whether a diff is already applied
The VCS port SHALL say whether a diff is already in the theatre's working tree. The git adapter SHALL answer with `git
apply --reverse --check`, and an empty diff SHALL read as applied.

#### Scenario: A diff applied by hand
- **WHEN** a diff has been applied to the theatre's working tree
- **THEN** the git adapter reads it as already applied, and checking it applies reports a conflict
