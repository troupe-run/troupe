## ADDED Requirements

<!-- Once this change is rebased onto agent-roles (S8, #910), this becomes a MODIFIED of S8's "A step names a role
only when exactly one agent holds it" and "The one-agent rule refuses whichever change breaks it": its "no agent
holds" row is replaced by the rows below (tasks 1.x). -->

### Requirement: A step's role may be held by people, and not by nobody
A step's `performer` MAY name a role that one or more people hold and no agent does: the step is then a person step
(spec: person-steps). With people configured, config SHALL refuse a role that a step names and nobody holds. With no
people configured, a role no agent holds SHALL be a person step anyone does.

#### Scenario: A role only people hold
- **WHEN** `sam` and `ada` hold `[editor]`, no actor does, and a person sets the step `review` of `publish` to
  `performer: editor`
- **THEN** config holds it, and `review` is a person step

#### Scenario: A role nobody holds
- **WHEN** people are configured, nobody holds `editor`, and a person sets the step `review` to `performer: editor`
- **THEN** it is refused, naming the step `review` of `publish` and saying nobody holds `editor`, with the fixes of
  giving it to a person (`troupe config set --json people.<handle>.roles='["editor"]'`) or naming an actor, and
  nothing is recorded

#### Scenario: No people configured
- **WHEN** config declares no people and no actor holds `editor`, and a person sets the step `review` to
  `performer: editor`
- **THEN** config holds it, and `review` is a person step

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
