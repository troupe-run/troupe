# config-renames Specification

## Purpose
Capability: `cap:config`

Renaming an actor or a runtime as one change, with `troupe config mv` or by moving its files, so that its history,
the runs recorded under its old name and changes made to it on other branches all follow it to the new name.

## Requirements

### Requirement: A rename is one entry naming the old name
`troupe config mv` SHALL record one `Config.Changed` whose entry has `path` set to the new name, `renamedFrom` set to
the old name, `before` set to the hash of the whole group it moves, and no `after`. Afterwards config SHALL hold the
group's values under the new name and nothing under the old one. Events recorded before the rename SHALL be left
exactly as they were.

#### Scenario: Renaming an actor
- **WHEN** config has the actor `tester` and a person runs `troupe config mv actors.tester actors.qa`
- **THEN** one `Config.Changed` is recorded with the entry `{"path": ["actors", "qa"], "renamedFrom": ["actors",
  "tester"], "before": <hash of tester's group>}`
- **AND** `troupe config get actors.qa` shows every value `tester` had, and `troupe config get actors.tester` shows
  nothing

#### Scenario: Renaming a runtime
- **WHEN** config has the runtime `gpu-box` and no actor names it, and a person runs `troupe config mv runtimes.gpu-box
  runtimes.gpu`
- **THEN** one change renames the runtime, and config holds its values under `runtimes.gpu`

#### Scenario: Earlier events don't change
- **WHEN** an actor is renamed
- **THEN** every event recorded before the rename reads byte for byte as it did

### Requirement: A runtime's rename carries the actors that name it
When a runtime is renamed, the same change SHALL set `runtime` to the new name on every actor that names the old
one, each as an ordinary entry.

#### Scenario: Two actors on a renamed runtime
- **WHEN** actors `tester` and `reviewer` have `runtime: gpu-box`, and a person runs `troupe config mv runtimes.gpu-box
  runtimes.gpu`
- **THEN** one change holds the rename entry and entries setting `actors.reviewer.runtime` and `actors.tester.runtime`
  to `gpu`

### Requirement: Only a whole actor, runtime, flow, role or person can be renamed
`config mv` SHALL be refused, recording nothing, with `config.move-not-entity`, when either path isn't
`actors.<name>`, `runtimes.<name>`, `flows.<name>`, `roles.<name>` or `people.<handle>`, or the two paths are of
different kinds. The new name SHALL be checked like any name of its kind: it SHALL NOT be reserved, or be the name
of an actor, role or flow, the built-in `director` included (spec: config, "Actors, roles and flows share one set of
names", "Some names are reserved").

#### Scenario: A value path
- **WHEN** a person runs `troupe config mv actors.tester.runner actors.tester.model`
- **THEN** it is refused with `config.move-not-entity`, saying only a whole actor, runtime, flow, role or person can
  be renamed

#### Scenario: Across kinds
- **WHEN** a person runs `troupe config mv actors.tester runtimes.tester`
- **THEN** it is refused with `config.move-not-entity`, saying a rename keeps its kind

#### Scenario: An invalid new name
- **WHEN** a person runs `troupe config mv actors.tester actors.Q_A`
- **THEN** it is refused, naming the rule for an actor's name, and nothing is recorded

#### Scenario: Renaming a flow
- **WHEN** a person runs `troupe config mv flows.review flows.check`
- **THEN** one change renames the flow, and `.troupe/flows/check.yaml` replaces `review.yaml`

#### Scenario: Renaming a role
- **WHEN** config declares `qa`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change renames the role, config declares `quality` with `qa`'s description and no `qa`, and
  `.troupe/roles/quality.yaml` replaces `qa.yaml`

#### Scenario: A role's description set on a branch that didn't rename it
- **WHEN** one branch renames `roles.qa` to `roles.quality`, another sets `roles.qa.description`, and they are merged
- **THEN** config holds that description at `roles.quality.description`, has no `roles.qa`, and has no conflict

#### Scenario: Renaming a role to troupe
- **WHEN** a person runs `troupe config mv roles.qa roles.troupe`
- **THEN** it is refused, naming `roles.troupe` as reserved, and nothing is recorded

#### Scenario: Renaming a person
- **WHEN** config declares the person `ada`, and a person runs `troupe config mv people.ada people.ada-l`
- **THEN** one change renames the person, config holds `ada`'s emails and roles under `people.ada-l` and has no
  `people.ada`, and `.troupe/people/ada-l.yaml` replaces `ada.yaml`

#### Scenario: A person's emails set on a branch that didn't rename them
- **WHEN** one branch renames `people.ada` to `people.ada-l`, another sets `people.ada.emails`, and they are merged
- **THEN** config holds those emails at `people.ada-l.emails`, has no `people.ada`, and has no conflict

#### Scenario: Renaming an actor to a role's name
- **WHEN** config declares the role `qa`, and a person runs `troupe config mv actors.tester actors.qa`
- **THEN** it is refused, naming the role `qa` and the actor `qa`, and nothing is recorded

#### Scenario: Renaming a flow to a reserved name
- **WHEN** a person runs `troupe config mv flows.review flows.discard`
- **THEN** it is refused, naming `flows.discard` as reserved, and nothing is recorded

#### Scenario: Renaming an actor to director
- **WHEN** a person runs `troupe config mv actors.lead actors.director`
- **THEN** it is refused, naming the built-in role `director`, and nothing is recorded

### Requirement: A rename needs its source and refuses an existing target
`config mv` SHALL be refused, recording nothing, with `config.move-source-missing` when config has nothing at the old
name, and with `config.move-target-exists` when config already holds the new name. There SHALL be no option that
overwrites the target.

#### Scenario: No such actor
- **WHEN** config has no actor `ghost` and a person runs `troupe config mv actors.ghost actors.qa`
- **THEN** it is refused with `config.move-source-missing`

#### Scenario: The target exists
- **WHEN** config has actors `tester` and `qa`, and a person runs `troupe config mv actors.tester actors.qa`
- **THEN** it is refused with `config.move-target-exists`, naming `actors.qa`, and both actors are unchanged

### Requirement: A built-in runtime's name is never renamed to or from
`config mv` SHALL be refused, recording nothing, with `config.move-built-in` when either name is one of troupe's
built-in runtimes, since a runtime in config with a built-in's name holds overrides of the built-in, not a runtime of
its own.

#### Scenario: Renaming a built-in's overrides
- **WHEN** config sets `runtimes.ollama.model`, and a person runs `troupe config mv runtimes.ollama runtimes.gpu`
- **THEN** it is refused with `config.move-built-in`, naming `ollama` as a built-in runtime

#### Scenario: Renaming onto a built-in's name
- **WHEN** a person runs `troupe config mv runtimes.gpu-box runtimes.openai`
- **THEN** it is refused with `config.move-built-in`

### Requirement: A change on another line follows a rename
When lines of history are merged, a change one line makes to an entity under its old name SHALL apply to the entity
under the name another line renamed it to, with no conflict. A history with no renames SHALL merge exactly as it did
before renames existed.

#### Scenario: A character set on a branch that didn't rename
- **WHEN** one branch renames `tester` to `qa`, another sets `actors.tester.character`, and they are merged
- **THEN** config holds that character at `actors.qa.character`, has no `actors.tester`, and has no conflict

#### Scenario: A rename and a rename back
- **WHEN** one branch renames `tester` to `qa` and back to `tester`, another sets `actors.tester.runner`, and they are
  merged
- **THEN** config holds that runner at `actors.tester.runner`, with no conflict

#### Scenario: Every clone agrees on a rename
- **WHEN** the same branches' events, renames among them, reach two clones in different orders
- **THEN** both clones work out the same config and the same conflicts

#### Scenario: A history with no renames
- **WHEN** a history holds no rename entry
- **THEN** config and conflicts are what they were before renames existed

### Requirement: A name after a rename is a new entity
A change made after a rename, on a line that holds the rename, to the old name SHALL make or change a new entity of
that name, and SHALL NOT follow the rename.

#### Scenario: A new tester after the rename
- **WHEN** a person renames `tester` to `qa`, then sets `actors.tester.runner=scripted` and `actors.tester.expect=[]`
- **THEN** config has both `qa`, with the old values, and a new `tester`

#### Scenario: A concurrent change still follows
- **WHEN** one branch renames `tester` to `qa` and then makes a new `tester`, another branch sets the old
  `tester`'s character, and they are merged
- **THEN** the character lands on `qa`, and the new `tester` is unchanged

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

### Requirement: An actor's rename carries the flows that name it
When an actor is renamed, the same change SHALL set `performer` on every flow step that names the old name, one entry per step
(`flows.<flow>.steps.<step>.performer`).

#### Scenario: A flow naming the actor twice
- **WHEN** the flow `review`'s steps `draft` and `redraft` are performed by writer, and a person runs `troupe config mv
  actors.writer actors.author`
- **THEN** one change holds the rename and the entries setting `flows.review.steps.draft.performer` and
  `flows.review.steps.redraft.performer` to `author`, and no other step

### Requirement: The built-in director's name is never renamed to or from
`config mv` SHALL be refused, recording nothing, with `config.move-built-in` when either name is `director`, since
`roles.director` in config holds an override of the built-in role's description, not a role of its own.

#### Scenario: Renaming director's override
- **WHEN** config sets `roles.director.description`, and a person runs `troupe config mv roles.director roles.lead`
- **THEN** it is refused with `config.move-built-in`, naming `director` as troupe's built-in role

#### Scenario: Renaming onto director
- **WHEN** a person runs `troupe config mv roles.qa roles.director`
- **THEN** it is refused with `config.move-built-in`

### Requirement: A role's rename carries every to that names it
When a role is renamed, by `config mv` or by moving its file by hand, the same change SHALL set to the new name the
theatre's `questions.to`, each actor's `questions.to`, and the `with.to` of each flow's `ask` steps, wherever they name
the old name, each ask step's as its own entry. Nothing else in them SHALL change.

#### Scenario: A role an actor, the theatre and a flow ask
- **WHEN** `theatre.questions.to` and `actors.writer.questions.to` are `qa`, the flow `release` has an `ask` step
  `sign-off` with `to: qa` and another, `confirm`, with `to: director`, and a person runs `troupe config mv roles.qa
  roles.quality`
- **THEN** one change holds the rename, sets `theatre.questions.to` and `actors.writer.questions.to` to `quality`, and
  sets `flows.release.steps.sign-off.with.to` to `quality`, leaving `confirm`'s `to: director`

#### Scenario: A role's file moved by hand
- **WHEN** `actors.writer.questions.to` is `qa`, and a person runs `git mv .troupe/roles/qa.yaml
  .troupe/roles/quality.yaml` and then `troupe sync`
- **THEN** one change holds the rename and sets `actors.writer.questions.to` to `quality`

#### Scenario: A role nothing names
- **WHEN** no `to` names `qa`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename alone

### Requirement: A role's rename carries the people who hold it
When a role is renamed, the same change SHALL set `roles` on every person whose list names the old role, replacing it
with the new name in place, each as an ordinary entry, in handle order.

#### Scenario: Two holders of a renamed role
- **WHEN** `sam` holds `[qa]` and `ada` holds `[director, qa]`, and a person runs `troupe config mv roles.qa
  roles.quality`
- **THEN** one change holds the rename entry and entries setting `people.ada.roles` to `[director, quality]` and
  `people.sam.roles` to `[quality]`

### Requirement: A role's rename carries the approvers that name it
When a role is renamed, the same change SHALL set `approvers` on every actor whose `approvers` name the old name, replacing the old name with the new one in place, each as an ordinary entry. A
list's order and every other name in it SHALL be kept.

#### Scenario: An actor's approvers
- **WHEN** `tester`'s approvers are `[troupe, qa]`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename and an entry setting `actors.tester.approvers` to `[troupe, quality]`

#### Scenario: A flow step's approvers
- **WHEN** the flow `review`'s step `review` is performed by `reviewer`, whose approvers are `[qa]`, and a person runs
  `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename and an entry setting `actors.reviewer.approvers` to `[quality]`, and nothing
  on the flow, whose steps have no approvers

#### Scenario: An actor that names another role
- **WHEN** `writer`'s approvers are `[troupe, director]`, and a person renames `roles.qa`
- **THEN** the change sets nothing on `writer`

#### Scenario: A flow that asks and approves the same role
- **WHEN** the flow `release` has an `ask` step `sign-off` with `to: qa`, and its step `ship` is performed by `shipper`,
  whose approvers are `[qa]`, and a person runs `troupe config mv roles.qa roles.quality`
- **THEN** one change holds the rename, an entry setting `flows.release.steps.sign-off.with.to` to `quality`, and one
  setting `actors.shipper.approvers` to `[quality]`
