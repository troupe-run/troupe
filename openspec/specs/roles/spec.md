# roles Specification

## Purpose

Capability: `cap:roles`, `cap:config`

Declares a theatre's roles in config, each with a description of what it's for in this theatre, keeps `director`
built in and `troupe` reserved, and gives every other kind one set of declared roles to check a role's name against.

## Requirements

### Requirement: A role is declared in config with a description
A role SHALL be declared as `roles.<name>` in the theatre's config, holding `description`, a text saying what the
role is for in this theatre. A role's name SHALL follow the rule for every entity's name: lowercase letters, digits
and `-`, starting with a letter, at most 64. Declaring a role SHALL be one change, recorded like any other.

#### Scenario: Declaring a role
- **WHEN** a person runs `troupe config set roles.qa.description="Checks behaviour before release"`
- **THEN** one change is recorded, and config's roles include `qa` with that description

#### Scenario: A role's name that isn't one
- **WHEN** a person runs `troupe config set roles.Q_A.description="Checks behaviour"`
- **THEN** it is refused, naming `roles.Q_A` and the rule for a name, and nothing is recorded

### Requirement: A role without a description is refused
A role SHALL have a description with at least one character that isn't white space. A change that would leave a
role in config without one SHALL be refused, recording nothing, naming the role's `description` path and saying a
role needs a description of what it's for.

#### Scenario: A role with no description
- **WHEN** a person sets `roles.qa` to `{"summary": "Checks behaviour"}` with `--json`
- **THEN** it is refused, naming `roles.qa` as holding a field the role schema doesn't define, without repeating it
- **AND** among its problems, `roles.qa.description` is named as needing a description of what the role is for
- **AND** nothing is recorded

#### Scenario: A blank description
- **WHEN** a person runs `troupe config set 'roles.qa.description=   '`
- **THEN** it is refused, naming `roles.qa.description` and saying a role needs a description of what it's for,
  and nothing is recorded

#### Scenario: A hand-written role file with no description
- **WHEN** `.troupe/roles/qa.yaml` holds only its schema lines and `summary: Checks behaviour`, and a person runs
  `troupe sync`
- **THEN** it is refused, naming `.troupe/roles/qa.yaml` and `roles.qa.description`, and nothing is recorded

### Requirement: A role's shape doesn't say who can hold it
A role SHALL hold only its description. Nothing in a role SHALL say whether a person or an agent may hold it, so
that letting agents hold roles later is an addition, not a change to roles.

#### Scenario: A field saying who holds it
- **WHEN** a person runs `troupe config set --json roles.qa.holders='["sam"]'`
- **THEN** it is refused, naming `roles.qa.holders` and saying a role has no such field, and nothing is recorded

### Requirement: director is built in
`director` SHALL always be declared, with a built-in description, whether or not config sets anything under it.
`roles.director.description` in config SHALL override the built-in description, and unsetting it SHALL bring the
built-in description back. `director` SHALL stay the default role for questions, and SHALL be the role a landing
conflict is recorded for (spec: landing-check), until it stops being built in.

#### Scenario: No roles in config
- **WHEN** config has no `roles`
- **THEN** the declared roles are `director` alone, with its built-in description

#### Scenario: Overriding director's description
- **WHEN** a person runs `troupe config set roles.director.description="Signs off each release"`
- **THEN** `director` is declared with that description, and `.troupe/roles/director.yaml` holds it

#### Scenario: Unsetting the override
- **WHEN** config overrides director's description, and a person runs `troupe config unset roles.director`
- **THEN** `director` is still declared, with its built-in description, and there's no `.troupe/roles/director.yaml`

#### Scenario: A landing conflict is recorded for director
- **WHEN** a flow's landing conflicts in `NOTES.md`, in a theatre that declares only `qa` besides `director`
- **THEN** the landing run's `Run.LandingConflicted` names role `director`

### Requirement: The declared roles are director and every role config declares
The roles a theatre declares SHALL be `director` and every role in config's `roles`, each with its name and the
description it has: config's when config sets one, else the built-in's. They SHALL be the one set every rule that
names a role checks against.

#### Scenario: A declared role beside director
- **WHEN** config declares `qa`
- **THEN** the declared roles are `director`, with its built-in description, and `qa`, with config's description

#### Scenario: A merge that declares a role on each branch
- **WHEN** one branch declares `qa` and another declares `ops`, and they are merged
- **THEN** the declared roles are `director`, `ops` and `qa`, with no conflict

### Requirement: A step names a role that one agent holds, or that no agent holds (a person's step)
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
