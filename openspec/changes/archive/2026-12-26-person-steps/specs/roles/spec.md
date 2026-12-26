## MODIFIED Requirements

### Requirement: A step names a role only when exactly one agent holds it
A step's `performer` MAY name a role that exactly one agent (an actor whose `roles` lists it) holds and no person
does, or that no agent holds: then it's a person step (spec: person-steps). Config SHALL refuse a role that a step
names and that more than one agent holds, that an agent and a person both hold, or that nobody holds while people are
configured. A role that no step names MAY be held by any number of agents and people.

#### Scenario: A step names a role one agent holds
- **WHEN** `claude-editor` holds `[editor]`, no person does, and a person sets the step `review` to
  `performer: editor`
- **THEN** config holds it

#### Scenario: A role nobody holds
- **WHEN** people are configured, nobody holds `editor`, and a person sets the step `review` to `performer: editor`
- **THEN** it is refused, naming the step `review` of `publish` and saying nobody holds `editor`, with the fixes of
  giving it to a person (`troupe config set --json people.<handle>.roles='["editor"]'`) or naming an actor, and
  nothing is recorded

#### Scenario: No people configured
- **WHEN** config declares no people and no actor holds `editor`, and a person sets the step `review` to
  `performer: editor`
- **THEN** config holds it, and `review` is a person step anyone does

### Requirement: The one-agent rule refuses whichever change breaks it
A change that breaks the one-agent rule SHALL be refused, whether it sets the step's `performer`, an actor's `roles`
or a person's `roles`, naming the flow and the step, the role and every holder, with a fix: name an agent as the
step's performer, or take the role from the holder the refusal names, as a full command. A merge that leaves it
broken SHALL be a conflict.

#### Scenario: A second agent takes a role a step names
- **WHEN** `claude-editor` holds `[editor]`, the step `review` of `publish` has `performer: editor`, and a person sets
  `actors.gpt-editor.roles` to `[editor]`
- **THEN** it is refused, naming `actors.gpt-editor.roles`, the step `review` of `publish`, the role `editor` and its
  agents `claude-editor` and `gpt-editor`, with the fix of naming one of them as the step's performer, and nothing is
  recorded

#### Scenario: A step names a role two agents hold
- **WHEN** `claude-editor` and `gpt-editor` both hold `[editor]`, and a person sets the step `review` to
  `performer: editor`
- **THEN** it is refused, naming the step's `performer`, the role and both agents

#### Scenario: A person takes a role an agent performs
- **WHEN** `claude-editor` holds `[editor]`, the step `review` has `performer: editor`, and a person sets
  `people.sam.roles` to `[editor]`
- **THEN** it is refused, naming `people.sam.roles`, the step, the role, the agent `claude-editor` and the person
  `sam`

#### Scenario: A role only people hold
- **WHEN** `sam` and `ada` hold `[editor]`, no actor does, and a person sets the step `review` of `publish` to
  `performer: editor`
- **THEN** config holds it, and `review` is a person step

#### Scenario: Taking the role from its one agent
- **WHEN** people are configured and none holds `editor`, `claude-editor` holds `[editor]`, the step `review` has
  `performer: editor`, and a person sets `actors.claude-editor.roles` to `[]`
- **THEN** it is refused, naming the step's `performer` and that nobody holds `editor`, and nothing is recorded

#### Scenario: Moving the role in one change
- **WHEN** `claude-editor` holds `[editor]`, the step `review` has `performer: editor`, and a person sets
  `actors.claude-editor.roles` to `[]` and `actors.gpt-editor.roles` to `[editor]` in one `troupe config set`
- **THEN** config holds it, and the step's performer is held by `gpt-editor`

#### Scenario: A role no step names
- **WHEN** no step names `reviewer`, and `claude-editor`, `gpt-editor` and the person `sam` all hold it
- **THEN** config holds it

#### Scenario: Two branches give the role to two agents
- **WHEN** `claude-editor` holds `[editor]` and no step names it, and one branch sets the step `review` to
  `performer: editor` while another sets `actors.gpt-editor.roles` to `[editor]`
- **THEN** merging them is a conflict naming the step, the role, its agents and both changes

## ADDED Requirements

### Requirement: Taking a step's role from its last holder is refused
A change that leaves a role a step names with no holder, with people configured, SHALL be refused, whether it sets a
person's `roles` or an actor's, naming the role and every step that names it, with the fix to give the role to someone
else first, in the same change, or to change the steps. A merge that leaves it unheld SHALL be a conflict.

#### Scenario: The last person gives the role up
- **WHEN** only `sam` holds `editor`, the step `review` of `publish` names it, and a person sets `people.sam.roles` to
  `[]`
- **THEN** it is refused, naming `editor` and the step `review` of `publish`, and nothing is recorded

#### Scenario: Handing the role over in one change
- **WHEN** only `sam` holds `editor`, and one `troupe config set` sets `people.sam.roles` to `[]` and
  `people.ada.roles` to `["editor"]`
- **THEN** config holds it, and `review` is done by whoever holds `editor`: ada

#### Scenario: Two branches
- **WHEN** only `sam` holds `editor` and no step names it, and one branch sets the step `review` to `performer: editor`
  while another sets `people.sam.roles` to `[]`
- **THEN** merging them is a conflict naming the step, the role and both changes
