# config Specification

## Purpose

Capability: `cap:config`

Holds a theatre's config as events with lineage, works out the config every command uses from them, including
across merged branches, and checks each change against config's kinds.

## Requirements

### Requirement: One stream per theatre
A theatre's config events SHALL be one stream, with the same id in every theatre.

#### Scenario: Two actors share one stream
- **WHEN** a person sets a value of `tester` and then a value of `reviewer`
- **THEN** both changes are events in the same stream, the second following the first

### Requirement: A command records one change
Each command that changes config SHALL record exactly one `Config.Changed` event for its own change, however many
values it changes. Separate commands SHALL NOT be combined into one event. A command that would change nothing SHALL
record nothing and say so. The sweep before a command records its own changes (spec: config-hand-edits).

#### Scenario: Several values in one command
- **WHEN** a person runs `troupe config set actors.tester.runner=scripted actors.tester.expect='["out/hello.txt"]'`
- **THEN** one `Config.Changed` is recorded, with an entry for each of the two values

#### Scenario: Two commands in a row
- **WHEN** a person runs `troupe config set` twice, with nothing in between
- **THEN** two `Config.Changed` events are recorded, each with its own change id and lineage

#### Scenario: Setting a value to what it already is
- **WHEN** a person sets `actors.tester.runner` to the runner it already has
- **THEN** nothing is recorded, and the command says nothing changed

### Requirement: A change entry holds the path, the old value's hash and the new value
Each entry in a `Config.Changed` SHALL hold the value's path as an array of keys, `before` as `sha256:` and the
SHA-256 of the old value's canonical JSON, and `after` as the new value. `before` SHALL be absent when the value
didn't exist, and `after` absent when it was removed. Neither SHALL be null. A rename entry also holds `renamedFrom`
and is described by "A rename is one entry naming the old name" (spec: config-renames).

#### Scenario: A changed value
- **WHEN** `actors.tester.runner` changes from `scripted` to `claude-code`
- **THEN** the entry's path is `["actors", "tester", "runner"]`, its `before` is the hash of `"scripted"`, and its
  `after` is `"claude-code"`

#### Scenario: A new value
- **WHEN** `actors.tester.character` is set for the first time
- **THEN** its entry has an `after` and no `before`

#### Scenario: The same canonical form as event ids
- **WHEN** a value's `before` is compared with the hash of the value as recorded in an earlier `after`
- **THEN** they are equal, for strings, numbers, booleans and arrays alike

### Requirement: Objects are groups, and every other value is whole
An object in config SHALL be a group of values, and a path into it SHALL name one of its values. A string, number,
boolean or array SHALL be one value, replaced and compared as a whole, never merged inside (#135). An entry's
`after` SHALL never be an object.

#### Scenario: Setting a value inside a group
- **WHEN** a person sets `actors.tester.options.script` to a list of steps
- **THEN** the change has one entry, for the path `["actors", "tester", "options", "script"]`, whose `after` is the
  whole list

#### Scenario: A value that is an object
- **WHEN** a person tries to set `actors.tester.runner` to a JSON object
- **THEN** it is refused, naming the path and saying an object is a group of values

### Requirement: A group is removed as one entry
Removing a group SHALL be one entry addressed to the group, whose `before` is the hash of the group's canonical JSON
and which has no `after`.

#### Scenario: Removing an actor
- **WHEN** a person runs `troupe config unset actors.tester`
- **THEN** one change is recorded, with one entry for the path `["actors", "tester"]` and no `after`
- **AND** `tester` is no longer in config

### Requirement: A group can be set whole from a file
Setting a group from a file SHALL replace the whole group in one change, with an entry for each value added, changed
or removed under it.

#### Scenario: Setting an actor from a file
- **WHEN** `tester` has `runner` and `options`, and a person sets `actors.tester` from a file holding `runner` and
  `expect`
- **THEN** one change is recorded, setting `expect`, setting `runner` if it differs, and removing `options`

### Requirement: Values are checked before a change is recorded
A change SHALL be refused, recording nothing, when the config it would make fails its kind's schema or, for an
actor, when its options fail its runner's published options schema. The error SHALL name the path and the rule. When
an object fits none of a schema's alternatives and exactly one alternative is left once those the object plainly
isn't are set aside, the error SHALL name what's wrong in that alternative, not the alternatives' description.

#### Scenario: A misspelt field
- **WHEN** a person sets `actors.tester.runnr`
- **THEN** it is refused, naming the path and saying the actor has no such field
- **AND** nothing is recorded

#### Scenario: Options the runner doesn't define
- **WHEN** a person sets `actors.tester.options.speed` for the scripted runner
- **THEN** it is refused, naming the path and the scripted runner's options schema

#### Scenario: An object that fits none of the alternatives is checked against the closest
- **WHEN** a person sets a scripted actor's options to `{"script": {"steps": [{"event": {"type": "init", "runner": "x"}}]}}`
- **THEN** it is refused, naming `actors.tester.options.script.steps.0.event.tools` as required and
  `actors.tester.options.script.steps.0.event.runner` as needing a group
- **AND** the error doesn't give a step's description, and doesn't end with two full stops

#### Scenario: Alternatives with no closest one are described
- **WHEN** a person sets an option whose alternatives are a boolean or one of a list to a text outside the list
- **THEN** it is refused with the option's description, ending with one full stop

### Requirement: A merge combines each line's net change
When the config stream has more than one head, config SHALL be worked out from both lines of history: for each
value, each line's net change since the lines split, from its first `before` to its last `after`. A line whose net
change ends where it began SHALL count as not changing the value. A line whose first changes to the value start from
different values SHALL count as changing it.

#### Scenario: Two branches change different actors
- **WHEN** one branch sets a value of `reviewer`, another sets a value of `tester`, and they are merged
- **THEN** config holds both changes, with no conflict

#### Scenario: A change and a change back
- **WHEN** one branch changes `tester`'s character and changes it back, another changes it to new text, and they
  are merged
- **THEN** config holds the new text, with no conflict

#### Scenario: Two branches make the same change
- **WHEN** two branches each set `actors.tester.runner` to `claude-code`, and are merged
- **THEN** config holds `claude-code`, with no conflict

#### Scenario: Every clone agrees
- **WHEN** the same branches' events reach two clones in different orders
- **THEN** both clones work out the same config and the same conflicts

#### Scenario: A line whose first changes start from different values is a change
- **WHEN** one branch changes `tester`'s character from new text to other text, and another line of history holds two
  concurrent changes to it, one from that new text and one from another value, which a settle joins, and the line
  ends at the new text
- **THEN** the two lines are in conflict, whatever order the events arrived in

#### Scenario: A removal another value's conflict leaves out
- **WHEN** one branch removes `tester` and another sets its character, a settle joins them, and two branches from the
  settle then conflict on `tester`'s `expect`, one of them by removing `tester`
- **THEN** every order the events arrive in works out the same config and the same conflicts

### Requirement: The history before the lines works out a value no line's change is left at
Where no line's change is left at a value, because the lines conflict or every one counts as not changing it, the
history before those lines SHALL work the value out by the same rule, never the order the events arrived in.

#### Scenario: A conflict after a settle shows the value the settle left
- **WHEN** two branches set `tester`'s character, one changing it to new text and the other changing it to other text
  and back, a write settles them, and two branches from the settle then set it to different text
- **THEN** the two later changes are in conflict, and config shows the new text the settle left, whatever order the
  events arrived in

#### Scenario: Lines after a settle that change a value back leave the value the settle left
- **WHEN** two branches set `tester`'s character, one changing it to new text and the other changing it to other text
  and back, a write settles them, and two branches from the settle each change it and change it back
- **THEN** config holds the new text the settle left, with no conflict, whatever order the events arrived in

### Requirement: Differing net changes to a value are a conflict between whole changes
Two lines whose net changes set one value to different things SHALL be in conflict. A conflict SHALL name each
conflicting change whole: its change id, who made it, when, and every entry in it.

#### Scenario: A window moved on one branch and narrowed on another
- **WHEN** one branch's change sets `min` from 0 to 5 and `max` from 10 to 15, another's sets `min` from 0 to 2, and
  they are merged
- **THEN** the two changes are in conflict
- **AND** the conflict shows both changes whole, including the first change's `max`

#### Scenario: A group removed on one branch and changed on another
- **WHEN** one branch removes `tester` and another changes `tester`'s character, and they are merged
- **THEN** the two changes are in conflict

### Requirement: A merged config that fails validation is a conflict
When the merged config fails its kind's schema, or an actor's options fail its runner's options schema, the changes
since the split that touched what failed SHALL be in conflict, even when no single value conflicts.

#### Scenario: Options that no longer suit the runner
- **WHEN** one branch changes `tester`'s runner, another changes options that only the old runner defines, and they
  are merged
- **THEN** the two changes are in conflict, naming the actor and the options schema it fails

### Requirement: Any conflict blocks config
While config has any conflict, every command that uses config SHALL refuse with `config.conflict`, listing each
conflict and the fix, except `config get` and a command whose changes, its sweep's included, resolve every conflict.

#### Scenario: Perform with a conflict elsewhere
- **WHEN** config has a conflict on `tester` and a person runs `troupe perform reviewer`
- **THEN** it is refused with `config.conflict`, naming the conflict on `tester`

#### Scenario: Config get shows the conflict
- **WHEN** config has a conflict and a person runs `troupe config get`
- **THEN** it shows the config with each conflict and both sides' changes

### Requirement: A change resolves conflicts by setting every conflicting value
The changes one command records while config has conflicts, its sweep's and its own, SHALL be accepted only if
together they set or unset every conflicting value, and SHALL be accepted when they change other values too. Changes
that leave a conflict SHALL be refused, naming what's left.

#### Scenario: Resolving a window
- **WHEN** a person resolves a conflict on `min` with `troupe config set …min=4 …max=14`
- **THEN** the change is recorded, config has no conflict, and lineage records who resolved it

#### Scenario: A change that resolves nothing
- **WHEN** config has a conflict on `tester` and a person sets a value of `reviewer` only
- **THEN** it is refused with `config.conflict`, naming the conflict left

### Requirement: Settling a fork is recorded with the next write
Reading a forked config stream SHALL record nothing. The next change recorded to it SHALL be preceded, in the same
batch, by a settling event whose parents are every head and whose state is the merged config.

#### Scenario: A read after a merge
- **WHEN** two branches' config changes are merged and a person runs `troupe config get`
- **THEN** no event is recorded

#### Scenario: The first write after a merge
- **WHEN** a person then runs `troupe config set`
- **THEN** one batch records a settling event naming both heads, then the change
- **AND** the stream has one head

### Requirement: Config's types are generated from its schemas
troupe's types for config SHALL be generated from the config schemas in `protocol/`, and the quality check SHALL fail
when they aren't what the schemas generate. Each type SHALL accept exactly what its schema accepts.

#### Scenario: A schema changed without its types
- **WHEN** a field is added to `actor.schema.json` and the types aren't regenerated
- **THEN** `scripts/check.py` fails, naming the generated file and the command that regenerates it

#### Scenario: Types and schemas agree
- **WHEN** generated inputs and near misses (unknown keys, wrong types, values outside a pattern) are checked by both
  a type and its schema
- **THEN** both accept or both refuse each one

### Requirement: Config's kinds are actors and runtimes
Config SHALL have seven kinds: `actors`, `runtimes`, `flows`, `sources`, `roles` and `people`, each a map of named
entities with a spec of its name, and `theatre`, one group of settings for the whole theatre. Any other top-level key
SHALL be refused, naming it and every kind. A change SHALL be checked against every rule spanning kinds, such as an
actor naming a runtime that exists.

#### Scenario: A kind that doesn't exist
- **WHEN** a person sets `services.openai.endpoint`
- **THEN** it is refused, naming `services` and the seven kinds

#### Scenario: Removing a runtime an actor uses
- **WHEN** config defines `runtimes.myhost`, `actors.tester.runtime` is `myhost`, and a person unsets
  `runtimes.myhost`
- **THEN** it is refused, naming `actors.tester.runtime`, and nothing is recorded

#### Scenario: A merge that removes a runtime an actor uses
- **WHEN** one branch unsets `runtimes.myhost` and another sets `actors.tester.runtime=myhost`, and they are merged
- **THEN** the merged config is a conflict, naming `actors.tester.runtime`

### Requirement: Config is worked out only from its events
troupe SHALL work out config only from the theatre's config events. A config file's content SHALL change config only
through the change the sweep records from it (spec: config-hand-edits), never by being read in place of the events.

#### Scenario: A hand edit changes config through the change it records
- **WHEN** a person changes `runner` in `.troupe/actors/tester.yaml` by hand, and runs `troupe config get
  actors.tester.runner`
- **THEN** it shows the edited runner
- **AND** a `Config.Changed` setting `actors.tester.runner` was recorded, so a clone that has the events and not the
  file works out the same config

### Requirement: The theatre holds theatre-wide settings
`theatre` SHALL hold settings that apply across the theatre, as its schema
(`protocol/schemas/config/theatre.schema.json`) describes. Where a step or an actor can also set a setting, the
theatre's value SHALL be the default they override, and the built-in default SHALL apply when none of them sets it.
`theatre` names no entity, so it SHALL NOT be renamed.

#### Scenario: Setting the theatre's role for questions
- **WHEN** a person runs `troupe config set theatre.questions.to=director`
- **THEN** config's `theatre.questions.to` is `director`, recorded as one change like any other

#### Scenario: Unsetting it
- **WHEN** the theatre sets `questions.to`, and a person runs `troupe config unset theatre.questions.to`
- **THEN** config's theatre has no settings, and questions go to the built-in default

#### Scenario: Two branches set it
- **WHEN** two branches each set `theatre.questions.to` to `director`, and they are merged
- **THEN** the merged config holds `director`, with no conflict

### Requirement: The theatre's first setting is the role questions go to
The theatre's first setting SHALL be `questions.to`, the role a question goes to (spec: questions), which SHALL name a
role the theatre declares (spec: roles), whether or not anyone holds it. A field the theatre's schema doesn't
describe, or a value it refuses, SHALL be refused, naming the path and what's valid, and nothing SHALL be recorded.

#### Scenario: A declared role
- **WHEN** config declares `qa`, and a person runs `troupe config set theatre.questions.to=qa`
- **THEN** config's `theatre.questions.to` is `qa`, recorded as one change like any other

#### Scenario: Declaring the role and naming it in one change
- **WHEN** config declares no `qa`, and a person runs `troupe config set roles.qa.description="Checks behaviour"
  theatre.questions.to=qa`
- **THEN** both are recorded in one change

#### Scenario: A role that can't be asked
- **WHEN** config declares only `director` and `qa`, and a person runs `troupe config set
  theatre.questions.to=reviewer`
- **THEN** it is refused, naming `theatre.questions.to` and the declared roles `director` and `qa`, without
  "reviewer", and nothing is recorded

#### Scenario: troupe isn't a role a question goes to
- **WHEN** a person runs `troupe config set theatre.questions.to=troupe`
- **THEN** it is refused, naming `theatre.questions.to` and the declared roles, and nothing is recorded

#### Scenario: A setting the theatre doesn't have
- **WHEN** a person runs `troupe config set theatre.colour=blue`
- **THEN** it is refused, naming `theatre.colour`, and nothing is recorded

### Requirement: The theatre sets a question's default time limit
The theatre's settings SHALL include `questions.timeout`, a duration longer than zero that's the default limit for a
question, and `questions.onTimeout`, `recommendation` or `fail`, what resume does after a question's deadline (spec:
questions). A step's own setting overrides each. Unset, a question has no limit, and a limit fails the step.

#### Scenario: Setting the theatre's limit
- **WHEN** a person runs `troupe config set theatre.questions.timeout=2d`
- **THEN** config's `theatre.questions.timeout` is `2d`, recorded as one change like any other

#### Scenario: An onTimeout the theatre doesn't take
- **WHEN** a person runs `troupe config set theatre.questions.onTimeout=ignore`
- **THEN** it is refused, naming `theatre.questions.onTimeout`, `recommendation` and `fail`, and nothing is recorded

### Requirement: An actor's question settings are checked when they're set
Setting an actor's `questions.to`, `questions.timeout` or `questions.onTimeout` SHALL be refused, recording nothing,
for a role the theatre doesn't declare, a timeout that isn't a duration longer than zero or `never`, an `onTimeout`
other than `recommendation` or `fail`, or a field `questions` doesn't have. The refusal SHALL name the path and what's
valid (for a role, every declared role), and never repeat the value. A declared role SHALL be accepted whether or not
anyone holds it.

#### Scenario: A declared role
- **WHEN** config declares `qa`, and a person runs `troupe config set actors.writer.questions.to=qa`
- **THEN** it is recorded, and writer's agent's questions go to `qa` when its call names no role

#### Scenario: A role that can't be asked
- **WHEN** a person runs `troupe config set actors.writer.questions.to=reviewer`, and config doesn't declare
  `reviewer`
- **THEN** it is refused, naming `actors.writer.questions.to` and the declared roles, without "reviewer", and nothing
  is recorded

#### Scenario: A timeout that isn't a duration
- **WHEN** a person runs `troupe config set actors.writer.questions.timeout=soon`
- **THEN** it is refused, naming `actors.writer.questions.timeout`, the duration form and `never`, without "soon"

#### Scenario: never on an actor
- **WHEN** a person runs `troupe config set actors.writer.questions.timeout=never`
- **THEN** config holds it, and writer's questions have no limit whatever the theatre sets

#### Scenario: A recommendation needs no check on an actor
- **WHEN** a person runs `troupe config set actors.writer.questions.onTimeout=recommendation`
- **THEN** config holds it, since an agent's question always brings a recommendation

### Requirement: The theatre, an actor and a flow's actor step take run limits
The theatre (`theatre.runs`), an actor (`actors.<name>.runs`) and a flow's actor step (`steps[i].runs`) SHALL each
take a `runs` group of run limits (spec: run-limits). A tool step SHALL NOT take one. Setting a malformed field, a
field `runs` doesn't take, or `runs` on a tool step SHALL be refused, naming the path and what's valid, never
repeating the value, and recording nothing.

#### Scenario: Setting an actor's run timeout
- **WHEN** a person runs `troupe config set actors.coder.runs.timeout=3h`
- **THEN** config's `actors.coder.runs.timeout` is `3h`, recorded as one change like any other

#### Scenario: Setting the theatre's transcript limit
- **WHEN** a person runs `troupe config set theatre.runs.transcriptMax=2GiB`
- **THEN** config's `theatre.runs.transcriptMax` is `2GiB`

#### Scenario: A tool step can't take run limits
- **WHEN** a flow's `wait` step is set with `runs: {timeout: 1h}`
- **THEN** it's refused, naming the step's `runs` and that only an actor step takes it, and nothing is recorded

### Requirement: Config's generated types may span files, each type in one
Config's generated types MAY be split across more than one file. Each type SHALL be generated once, and every type
SHALL be importable from the one module config's types are read from. The quality check SHALL check every generated
file, and SHALL fail on a file in the generated types' package that the schemas don't generate.

#### Scenario: A file the schemas don't generate
- **WHEN** the generated types' package holds a file the schemas don't generate
- **THEN** `scripts/check.py` fails, naming that file and the command that regenerates the types

#### Scenario: A type two schemas use
- **WHEN** a definition is used by more than one config schema
- **THEN** its type is generated once, and each schema's types use that one type

#### Scenario: Every type from one module
- **WHEN** a config type is imported from the module config's types are read from
- **THEN** it's the same type its own generated file defines

### Requirement: Actors, roles and flows share one set of names
An actor, a role and a flow SHALL NOT share a name, so a name a step or `troupe perform` gives means one of them.
The built-in role `director` SHALL count as a role named `director` whether or not config declares it. Setting one
with another's name SHALL be refused with `config.invalid`, naming both and the `troupe config mv` that renames the
one set, and a merge that leaves both SHALL be a conflict. A clash with `director` SHALL be fixed by renaming the
actor or flow.

#### Scenario: A role named like an actor
- **WHEN** config has the actor `qa` and a person runs `troupe config set roles.qa.description="Checks behaviour"`
- **THEN** it is refused, naming `roles.qa` and the actor `qa`, with the fix `troupe config mv roles.qa
  roles.<name>`, and nothing is recorded

#### Scenario: An actor named like a role
- **WHEN** config declares the role `qa` and a person sets the actor `qa`
- **THEN** it is refused, naming the role `qa` and the actor `qa`, and nothing is recorded

#### Scenario: A flow named like a role
- **WHEN** config declares the role `editor` and a person sets the flow `editor`
- **THEN** it is refused, naming the role `editor` and the flow `editor`, and nothing is recorded

#### Scenario: A flow named like an actor
- **WHEN** config has the actor `review` and a person sets the flow `review`
- **THEN** it is refused, naming the actor `review`, and nothing is recorded

#### Scenario: An actor named like the built-in role
- **WHEN** config declares no roles and a person sets the actor `director`
- **THEN** it is refused, naming the built-in role `director`, with the fix `troupe config mv actors.director
  actors.<name>`, and nothing is recorded

#### Scenario: Two branches take one name
- **WHEN** one branch sets the actor `qa`, another declares the role `qa`, and they are merged
- **THEN** config has a conflict between the two changes, naming the shared-names rule

#### Scenario: Config that already shares a name
- **WHEN** config recorded before this rule holds the actor `qa` and the role `qa`, and a person sets any other value
- **THEN** it is refused with `config.invalid`, naming `qa`'s clash and the rename that fixes it, and nothing is
  recorded

#### Scenario: Performing a name config holds twice
- **WHEN** config recorded before this rule holds the actor `review` and the flow `review`, and a person runs
  `troupe perform review`
- **THEN** it is refused with `config.invalid`, naming both and the rename that fixes it, and no performance or run is
  recorded

### Requirement: Some names are reserved
`troupe`, `land`, `discard` and `stop` SHALL be reserved: `troupe` is troupe itself, as its landing check is recorded, and `land`,
`discard` and `stop` are the built-in ends a flow's step can go to. No actor, role, flow or step SHALL take one.
Setting one SHALL be refused with `config.invalid`, recording nothing, naming the path and saying what the name is
reserved for; a reserved name from inside a value SHALL be named by the group it's in. Every name check SHALL use the
one set.

#### Scenario: Declaring the role troupe
- **WHEN** a person runs `troupe config set roles.troupe.description="Automatic checks"`
- **THEN** it is refused, naming `roles.troupe` and troupe itself, as its landing check is recorded, and nothing is recorded

#### Scenario: A reserved name from inside a value
- **WHEN** a person sets `roles` from a file holding a role named `troupe`
- **THEN** it is refused, naming `roles` and saying it holds the reserved `troupe`, and nothing is recorded

#### Scenario: An actor named for a built-in end
- **WHEN** a person sets the actor `discard`
- **THEN** it is refused, naming `actors.discard` and saying `discard` is a built-in end of a flow, and nothing is
  recorded

#### Scenario: A flow named stop
- **WHEN** a person sets the flow `stop`
- **THEN** it is refused, naming `flows.stop` and saying `stop` is a built-in end of a flow, and nothing is recorded

#### Scenario: A role named land
- **WHEN** a person sets the role `land`
- **THEN** it is refused, naming `roles.land` and saying `land` is a built-in end of a flow, which lands the work, and
  nothing is recorded

#### Scenario: An actor named troupe
- **WHEN** a person sets the actor `troupe`
- **THEN** it is refused, naming `actors.troupe` and troupe itself, as its landing check is recorded, and nothing is recorded

#### Scenario: Config that already holds a reserved name
- **WHEN** config recorded before this rule holds the actor `troupe`, and a person sets any other value
- **THEN** it is refused with `config.invalid`, naming `actors.troupe`, with the fix `troupe config mv actors.troupe
  actors.<name>`, and nothing is recorded

#### Scenario: Performing a reserved name
- **WHEN** config recorded before this rule holds the actor `stop`, and a person runs `troupe perform stop`
- **THEN** it is refused with `config.invalid`, naming `actors.stop` as reserved, and no performance or run is
  recorded
