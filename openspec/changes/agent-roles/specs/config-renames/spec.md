## ADDED Requirements

### Requirement: A role's rename carries the agents that hold it and the steps it performs
When a role is renamed, the same change SHALL set `roles` on every actor whose list names the old role, replacing it
with the new name in place, and `performer` on every flow step that names the old role, each as an ordinary entry,
in path order.

#### Scenario: Renaming an agent's role
- **WHEN** `claude-editor` holds `[editor]`, the step `review` of `publish` has `performer: editor`, and a person runs
  `troupe config mv roles.editor roles.copy-editor`
- **THEN** one change holds the rename entry and entries setting `actors.claude-editor.roles` to `[copy-editor]` and
  `flows.publish.steps.review.performer` to `copy-editor`
