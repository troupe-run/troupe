## ADDED Requirements

### Requirement: An actor declares the roles it holds
An actor MAY set `roles`, a list of the roles it holds. Each SHALL be a declared role, named once; a role that isn't
declared, or one listed twice, SHALL be refused, naming the actor's `roles` and the role. Absent, or empty, the actor
holds no role.

#### Scenario: An agent holds a role
- **WHEN** config declares the role `editor`, and a person runs
  `troupe config set --json actors.claude-editor.roles='["editor"]'`
- **THEN** config holds it, and `.troupe/actors/claude-editor.yaml` lists `roles: [editor]`

#### Scenario: A role that isn't declared
- **WHEN** a person sets `actors.claude-editor.roles` to `[nobody]` and no role `nobody` is declared
- **THEN** it is refused, naming `actors.claude-editor.roles`, that `nobody` isn't a declared role, and the command
  that declares it, and nothing is recorded

#### Scenario: A role listed twice
- **WHEN** a person sets `actors.claude-editor.roles` to `[editor, editor]`
- **THEN** it is refused, naming `actors.claude-editor.roles` and that `editor` is listed twice

### Requirement: An actor can't hold a built-in role
A role that is built in SHALL be refused in an actor's `roles`, naming it and the fix of declaring a role of the
theatre's own. Today that is `director`; the refusal SHALL lift for a name once it's no longer built in.

#### Scenario: The built-in director
- **WHEN** a person sets `actors.claude-editor.roles` to `[director]` while `director` is built in
- **THEN** it is refused, naming `actors.claude-editor.roles`, that `director` is built in, and the fix
  `troupe config set roles.<name>.description="…"` to declare a role of the theatre's own, and nothing is recorded
