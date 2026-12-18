# config-hand-edits Specification

## Purpose

Capability: `cap:config`, `cap:projections`, `cap:lineage`

Reads a person's edits to the config files under `.troupe/` back into config, recording each meaningful one as a
change with lineage, and never mistaking a half-saved or invalid file for a removal.

## Requirements

### Requirement: Every command that uses config sweeps first
Before `troupe perform`, `troupe config set`, `troupe config unset`, `troupe config get` and `troupe sync` use config,
troupe SHALL sweep the config files: read each one's values, and record each meaningful hand edit before the command
goes on. The command SHALL then use config as the sweep left it.

#### Scenario: Perform uses a hand edit
- **WHEN** a person changes `runner` in `.troupe/actors/tester.yaml` from `scripted` to `claude-code`, and runs
  `troupe perform tester --rehearse`
- **THEN** the rehearsal shows the runner `claude-code`

#### Scenario: Config get shows what the file says
- **WHEN** a person changes `runner` in `.troupe/actors/tester.yaml` to `claude-code`, and runs `troupe config get
  actors.tester.runner`
- **THEN** it prints `claude-code`
- **AND** one change is recorded, setting `actors.tester.runner`

#### Scenario: The command reports the edit
- **WHEN** a person edits `.troupe/actors/tester.yaml` and runs `troupe config set actors.reviewer.runner=scripted`
- **THEN** a `config.hand-edit-recorded` notice names the file and the change id of what was recorded

#### Scenario: A command that doesn't use config doesn't sweep
- **WHEN** a person edits `.troupe/actors/tester.yaml` and runs `troupe status`
- **THEN** nothing is recorded

### Requirement: Only a change in values is a change
The sweep SHALL compare a file's values with what config holds for that file, and SHALL record only values that
differ. Comments, key order, quoting, indentation and blank lines SHALL never be a change, and a file whose values are
what config holds SHALL be left as it is.

#### Scenario: A comment and a new order
- **WHEN** a person adds a comment to `.troupe/actors/tester.yaml`, moves `expect` above `runner`, and runs `troupe
  sync`
- **THEN** nothing is recorded, and the file is byte for byte as the person left it

#### Scenario: Several edits between two commands
- **WHEN** a person changes an actor's `model` from `a` to `b` and then to `c` between two commands
- **THEN** the sweep records one change, from `a` to `c`

#### Scenario: An edit and its undo between two commands
- **WHEN** a person changes `model` from `a` to `b` and back to `a` between two commands
- **THEN** the sweep records nothing

#### Scenario: A character edited
- **WHEN** a person edits `.troupe/actors/tester.md` and runs `troupe sync`
- **THEN** one change sets `actors.tester.character` to the file's whole text, byte for byte

### Requirement: Each edited file is recorded as its own change by an unknown author
The sweep SHALL record each file whose values changed as one `Config.Changed`, whose lineage has the actor kind
`unknown`, `via` `file`, no reason, and `vcs.source` naming the file with its content hash before and after. Its
`files` SHALL hold the file's hash. One sweep's changes SHALL share one change id, apart from the command's own.

#### Scenario: The lineage of a hand edit
- **WHEN** `TROUPE_ACTOR` names a person, they edit `.troupe/actors/tester.yaml` by hand, and run `troupe sync`
- **THEN** the change's actor has kind `unknown`, not the person, and its `via` is `file`
- **AND** its `vcs.source` names `.troupe/actors/tester.yaml`, with the hash of the bytes troupe last saw as `before`
  and of the edited bytes as `after`

#### Scenario: Two files edited
- **WHEN** a person edits `.troupe/actors/tester.yaml` and `.troupe/actors/reviewer.md`, and runs `troupe sync`
- **THEN** two changes are recorded, one naming each file, with the same change id

#### Scenario: A hand edit before a config set
- **WHEN** a person edits `.troupe/actors/tester.yaml` by hand, and runs `troupe config set
  actors.reviewer.runner=scripted`
- **THEN** the hand edit's change is recorded first, with actor `unknown`, then the person's change, with its own
  change id

### Requirement: Adding or deleting a file adds or removes what it held
A config file that config doesn't hold SHALL be read as adding what it holds. A config file this clone had at its
last sync, and that's gone, SHALL be read as removing what it held: an actor's `.md` file its character, and its
`.yaml` and `.md` files together the actor. A missing file this clone never had SHALL be written again from config,
never read as a removal.

#### Scenario: A new actor
- **WHEN** a person writes `.troupe/actors/qa.yaml` with a runner and an effect check, and runs `troupe sync`
- **THEN** one change adds the actor `qa`

#### Scenario: A deleted character
- **WHEN** a person deletes `.troupe/actors/tester.md` and runs `troupe sync`
- **THEN** one change removes `actors.tester.character`, and the file isn't written again

#### Scenario: A deleted actor
- **WHEN** a person deletes `.troupe/actors/tester.yaml` and `.troupe/actors/tester.md`, and runs `troupe sync`
- **THEN** one change removes the group `actors.tester`

#### Scenario: A character left without its actor
- **WHEN** a person deletes `.troupe/actors/tester.yaml` but not `.troupe/actors/tester.md`, and runs `troupe sync`
- **THEN** it is refused with `config.file-invalid`, saying the actor needs its `.yaml` file and that deleting both
  files removes the actor
- **AND** when another actor's `.yaml` file arrived in the same sweep, the fix also says to move the `.md` file with
  it, or to rename with `troupe config mv`
- **AND** nothing is recorded

#### Scenario: A file this clone never had is written, not removed
- **WHEN** a clone's config has the actor `tester`, its files were never committed, and a person runs `troupe sync`
- **THEN** `.troupe/actors/tester.yaml` and `.troupe/actors/tester.md` are written from config, each with a
  `config.file-rewritten` notice, and nothing is recorded

#### Scenario: The record of the files this clone had is missing or unreadable
- **WHEN** troupe's record of the config files this clone had is gone or can't be read, `.troupe/actors/tester.md`
  is missing, and a person runs `troupe sync`
- **THEN** the file is written again from config, never read as removing the character
- **AND** when the record couldn't be read, a `config.present-unreadable` notice names it

#### Scenario: A file a git pull deleted
- **WHEN** this clone had `.troupe/actors/tester.md` at its last sync, a `git pull` deletes it with no change to
  config from the other side, and a person runs `troupe sync`
- **THEN** a change by the `unknown` actor removes `actors.tester.character`
- **AND** its `config.hand-edit-recorded` notice says it was recorded from the file going missing

#### Scenario: A runtime file deleted
- **WHEN** config sets `runtimes.openai.model`, and a person deletes `.troupe/runtimes/openai.yaml` and runs `troupe
  sync`
- **THEN** one change removes the group `runtimes.openai`

### Requirement: A restored file is recorded as an edit
A file put back to an earlier version, by `git restore`, `git checkout` of the file, or any other means, SHALL be
read like any other hand edit: when its values differ from config, the difference SHALL be recorded, and the file SHALL
stay as restored, even when troupe wrote that version.

#### Scenario: An edit undone with git restore
- **WHEN** a person changes `runner` in `.troupe/actors/tester.yaml` from `scripted` to `claude-code`, runs `troupe
  sync`, then runs `git restore .troupe/actors/tester.yaml` and `troupe sync`
- **THEN** a second change sets `actors.tester.runner` back to `scripted`, and the file is as git restored it

#### Scenario: A file restored from an earlier commit
- **WHEN** config has changed `tester`'s runner since an earlier commit, and a person runs `git checkout <commit> --
  .troupe/actors/tester.yaml` and `troupe sync`
- **THEN** a change sets the runner to the earlier commit's, and the file is as git checked it out

### Requirement: A file with no values is never a removal
A config file that is present but holds no values, because it is empty or holds only its schema lines, SHALL be
refused with `config.file-invalid`, saying that deleting the file removes what it held. It SHALL NOT be read as
removing anything, and nothing from any file SHALL be recorded.

#### Scenario: An editor's empty file mid-save
- **WHEN** `.troupe/actors/tester.yaml` is empty and a person runs `troupe perform tester`
- **THEN** it is refused with `config.file-invalid`, naming the file and saying it's empty
- **AND** nothing is recorded, `tester` is unchanged in config, and the run doesn't start

#### Scenario: Only the schema lines left
- **WHEN** `.troupe/runtimes/openai.yaml` holds only its language-server comment and its `$schema` key, and a person
  runs `troupe sync`
- **THEN** it is refused with `config.file-invalid`, saying to delete the file to remove the runtime

#### Scenario: An empty character file
- **WHEN** `.troupe/actors/tester.md` is empty and a person runs `troupe sync`
- **THEN** it is refused with `config.file-invalid`, saying that deleting the file removes the character

### Requirement: An invalid file is refused, never skipped
A config file that doesn't parse, or whose values fail its kind's schema or, for an actor, its runner's options
schema, SHALL be refused with `config.file-invalid`, naming the file, the rule and the fix, without repeating the
value. Nothing from any file SHALL be recorded, and the command SHALL NOT go on.

#### Scenario: YAML that doesn't parse
- **WHEN** `.troupe/actors/tester.yaml` has a tab where YAML needs spaces, and a person runs `troupe sync`
- **THEN** it is refused with `config.file-invalid`, naming the file, the line and the column
- **AND** nothing is recorded

#### Scenario: A misspelt field
- **WHEN** a person renames `runner` to `runnr` in `.troupe/actors/tester.yaml`, and runs `troupe sync`
- **THEN** it is refused with `config.file-invalid`, naming the file and saying the actor has no field `runnr`

#### Scenario: Options the runner doesn't define
- **WHEN** a person adds `speed: 3` under `options` in a scripted actor's file, and runs `troupe sync`
- **THEN** it is refused with `config.file-invalid`, naming the file, `actors.tester.options.speed` and the scripted
  runner's options schema

#### Scenario: One invalid file stops every file's edit
- **WHEN** a person edits `.troupe/actors/tester.yaml` validly and leaves `.troupe/actors/reviewer.yaml` invalid, and
  runs `troupe sync`
- **THEN** it is refused with `config.file-invalid`, naming `reviewer.yaml`
- **AND** nothing is recorded for either file

#### Scenario: Another kind's schema
- **WHEN** `$schema` in `.troupe/actors/tester.yaml` names the runtime schema, and a person runs `troupe sync`
- **THEN** it is refused with `config.file-invalid`, saying the file must name the actor schema

### Requirement: A file that changes while troupe reads it is read again
The sweep SHALL check that a file is the same before and after it reads it. A file that changed SHALL be read again, a
bounded number of times set by a named setting's default, and then refused with `config.file-changing`, naming the
file and saying to finish saving it.

#### Scenario: A save during the read
- **WHEN** a file changes once while the sweep reads it, then stays still
- **THEN** the sweep reads it again and records its final values

#### Scenario: A file that keeps changing
- **WHEN** a file changes every time the sweep reads it
- **THEN** it is refused with `config.file-changing`, naming the file, and nothing is recorded

### Requirement: troupe's own writes are never read as edits
A file troupe wrote, or wrote back surgically, SHALL read back as in line, so the next sweep records nothing for it. A
staged write that a recorded change vouches for SHALL be finished before the sweep reads its target.

#### Scenario: A config set, then another command
- **WHEN** a person runs `troupe config set actors.tester.model=b` on a file they had formatted by hand, then
  `troupe sync`
- **THEN** the sync records nothing and writes nothing

#### Scenario: A write a crash cut short
- **WHEN** troupe recorded a change and stopped before moving `.tester.yaml.troupe~` into place, and the next command
  runs
- **THEN** the staged file is moved into place, and the sweep records nothing for `tester.yaml`

### Requirement: A file git merged from troupe's versions isn't read as an edit
A config file git merged from versions troupe wrote, as config-files defines it, SHALL NOT be read by the sweep while
it is still what git made, and follows the rules for merged files. Once a person has edited it, with no conflict
markers left, it SHALL be read as their edit.

#### Scenario: A clean merge left as git made it
- **WHEN** git merged `.troupe/actors/tester.yaml` cleanly from two versions troupe wrote, and a person runs `troupe
  sync`
- **THEN** the sweep records nothing for it, and the file is rewritten from the merged config if it differs

#### Scenario: A conflict resolved by hand
- **WHEN** git left `.troupe/actors/tester.yaml` conflicted from two versions troupe wrote, the person removes every
  conflict marker, keeping `runner: claude-code`, and runs `troupe sync`
- **THEN** the file is read as their edit, and config's runner is `claude-code`

#### Scenario: Markers still in the file
- **WHEN** the person removed some of the markers but not all, and runs `troupe sync`
- **THEN** the sweep doesn't read it, and the file is rewritten from the merged config, keeping a copy, as before

### Requirement: Hand edits resolve config's conflicts
While config has conflicts, the values a hand-edited file holds at each conflicting path SHALL count as setting them,
even when one equals a side's value, and a conflicting value whose file was deleted SHALL count as unsetting it. The
sweep's changes and the command's own SHALL be recorded in one batch only if together they set or unset every
conflicting value.

#### Scenario: A hand edit resolves a conflict
- **WHEN** two merged branches set `actors.tester.runner` to `scripted` and `claude-code`, and a person sets
  `runner: claude-code` in `.troupe/actors/tester.yaml` and runs `troupe sync`
- **THEN** a change by the `unknown` actor sets the runner to `claude-code`, after a settle naming both heads
- **AND** config has no conflict, and the sync goes on to write the files

#### Scenario: A value that matches neither side
- **WHEN** the branches set the runner to `scripted` and `claude-code`, and the person sets `runner: ollama` in the
  file
- **THEN** the conflict is resolved, and config's runner is `ollama`

#### Scenario: A partial resolution
- **WHEN** the branches conflict on both `actors.tester.runner` and `actors.reviewer.model`, and the person edits
  only `.troupe/actors/tester.yaml`'s runner and runs `troupe sync`
- **THEN** it is refused with `config.conflict`, naming `actors.reviewer.model` as left
- **AND** nothing is recorded, and `.troupe/actors/tester.yaml` keeps the person's edit

#### Scenario: Two conflicting values in one edited file
- **WHEN** the branches conflict on both `actors.tester.runner` and `actors.tester.model`, git merged
  `.troupe/actors/tester.yaml` without markers, and the person edits only its runner and runs `troupe sync`
- **THEN** both conflicts are resolved: the runner to the person's edit, and the model to the value the file holds
- **AND** the change records both values
- **AND** the output names both conflicts it resolved, and the value it took for each

#### Scenario: A partial resolution finished by the command
- **WHEN** the person edits `tester`'s runner in its file, and runs `troupe config set actors.reviewer.model=m`
- **THEN** one batch records the settle, the hand edit's change and the person's change, and config has no conflict

#### Scenario: Config get with a partial resolution
- **WHEN** the person edits only `tester`'s runner, and runs `troupe config get`
- **THEN** nothing is recorded, it shows both conflicts, and a notice says the edit to `.troupe/actors/tester.yaml`
  isn't recorded until every conflicting value is set

#### Scenario: Taking a side with git
- **WHEN** the branches conflict on `tester`'s runner, git left `.troupe/actors/tester.yaml` conflicted, and the person
  runs `git checkout --theirs .troupe/actors/tester.yaml` and `troupe sync`
- **THEN** the file is read as their edit, and config's runner is the other branch's

#### Scenario: A merge git made resolves nothing
- **WHEN** the branches conflict on `tester`'s runner, `.troupe/actors/tester.yaml` is still the merge git made from
  versions troupe wrote, and a person runs `troupe perform tester`
- **THEN** it is refused with `config.conflict`, and nothing is recorded

### Requirement: Every conflict a hand edit resolves is named
When a command's sweep resolves a config conflict, the command SHALL report a `config.conflict-resolved` notice for
each conflicting value, naming the path, the file it came from, the value taken (or that it was unset), and the
changes that were in conflict, so nothing is resolved without the person seeing it.

#### Scenario: Sync names what it resolved
- **WHEN** the branches conflict on `actors.tester.runner`, the person sets `runner: claude-code` in
  `.troupe/actors/tester.yaml`, and runs `troupe sync`
- **THEN** a `config.conflict-resolved` notice names `actors.tester.runner`, `.troupe/actors/tester.yaml`,
  `claude-code`, and the two changes that set it differently

#### Scenario: Another command names it too
- **WHEN** the same edit is swept by `troupe perform tester`
- **THEN** the same notice is reported before the run starts

#### Scenario: A rehearsal names what it would resolve
- **WHEN** the person runs `troupe sync --rehearse` instead
- **THEN** the output names the conflict it would resolve and the value it would take, and nothing is recorded

### Requirement: A sweep can be rehearsed
`troupe sync --rehearse`, and every command's `--rehearse`, SHALL show the hand edits the sweep would record, file by
file, with every check the real sweep runs, and SHALL record nothing and write nothing.

#### Scenario: Rehearsing a sync after a hand edit
- **WHEN** a person edits `.troupe/actors/tester.yaml` and runs `troupe sync --rehearse`
- **THEN** it shows the change it would record for the file, and exits with the "would change" code
- **AND** nothing is recorded or written

#### Scenario: Rehearsing a sweep that would be refused
- **WHEN** `.troupe/actors/tester.yaml` is empty and a person runs `troupe sync --rehearse`
- **THEN** it exits with the code of `config.file-invalid`, naming the file

### Requirement: An edit undone by hand is reported as abandoned
When a sweep records a hand edit that puts a file's values back to what they were before an earlier run of recorded
changes to that file, whoever made those changes, the command SHALL report a `config.edit-abandoned` notice naming
the file, the changes since, and whether they can be dropped. Values are compared, never formatting.

#### Scenario: An edit undone with git restore
- **WHEN** a person changes `runner` in `.troupe/actors/tester.yaml` from `scripted` to `claude-code`, runs `troupe
  sync`, then runs `git restore .troupe/actors/tester.yaml` and `troupe sync`
- **THEN** the second sync records the edit back, and reports `config.edit-abandoned` naming the file and both
  changes, saying they can be dropped
- **AND** the notice names `troupe config drop` and `troupe config keep` with the second sync's change id

#### Scenario: Back with a comment the original didn't have
- **WHEN** the person puts `runner: scripted` back by hand, with a comment the file didn't have before, and runs
  `troupe sync`
- **THEN** `config.edit-abandoned` is reported, since the values are back

#### Scenario: Several steps undone
- **WHEN** `runner` goes from `scripted` to `claude-code` and then to `ollama`, with a `troupe sync` after each, and
  the file is then restored and synced
- **THEN** `config.edit-abandoned` names all three changes

#### Scenario: A partial undo
- **WHEN** a person changes `runner` and `model`, syncs, then puts back only `runner` and syncs
- **THEN** no `config.edit-abandoned` is reported

#### Scenario: A config set undone by git restore
- **WHEN** a person runs `troupe config set actors.tester.model=b`, then `git restore .troupe/actors/tester.yaml` and
  `troupe sync`
- **THEN** `config.edit-abandoned` names the config set's change and the edit back

#### Scenario: Only the latest round trip
- **WHEN** `runner` goes `scripted`, `claude-code`, `scripted`, `claude-code`, `scripted`, with a sync after each
- **THEN** the last sync's notice names only the last two changes

#### Scenario: A stash is a restore like any other
- **WHEN** a person edits `.troupe/actors/tester.yaml`, syncs, runs `git stash` and `troupe sync`
- **THEN** `config.edit-abandoned` is reported, as for any restore

#### Scenario: A deleted actor restored
- **WHEN** a person deletes `.troupe/actors/tester.yaml` and `.troupe/actors/tester.md`, syncs, restores both with
  `git restore` and syncs
- **THEN** one `config.edit-abandoned` names both files, the removal and the two edits back

### Requirement: An abandoned edit that can't be dropped says why
An abandoned edit SHALL be droppable only when its changes are the end of the config stream, nothing refers to them,
they change nothing outside the files that went back, and each is alone in an uncommitted event file of this branch.
Otherwise its notice SHALL say it is kept and name the first reason that holds, and what blocks it.

#### Scenario: A run used the edit
- **WHEN** a person edits `tester.yaml`, runs `troupe perform tester`, restores the file and runs `troupe sync`
- **THEN** `config.edit-abandoned` says the changes are kept because the run used them, naming the run

#### Scenario: Restored, then performed
- **WHEN** a person edits `tester.yaml`, syncs, restores the file and runs `troupe perform tester`
- **THEN** before the run starts, `config.edit-abandoned` says the changes are kept because the run uses them

#### Scenario: Committed
- **WHEN** a person edits `tester.yaml`, syncs, commits, restores the file and syncs
- **THEN** `config.edit-abandoned` says the changes are kept because they're committed

#### Scenario: A change builds on it
- **WHEN** a person edits `tester.yaml`, syncs, restores the file and runs `troupe config set
  actors.reviewer.model=m`
- **THEN** `config.edit-abandoned` says the changes are kept because the config set's change builds on them

#### Scenario: Another file changed in between
- **WHEN** a person edits `tester.yaml` and syncs, edits `reviewer.yaml` and syncs, then restores `tester.yaml` and
  syncs
- **THEN** `config.edit-abandoned` says the changes are kept because the edit to `reviewer.yaml` is among them

### Requirement: A person drops or keeps an abandoned edit
`troupe config drop <change>` SHALL remove the abandoned edit's events, recording nothing and writing no config file,
and only while it can be dropped; otherwise it SHALL be refused, naming why, and remove nothing. `troupe config keep
<change>` SHALL keep them and stop troupe asking about them. Nothing SHALL be dropped without a drop.

#### Scenario: Dropping a round trip
- **WHEN** a person edits `tester.yaml`, syncs, restores it, syncs, and runs `troupe config drop <change>` with the
  change id the notice named
- **THEN** the event files of both syncs are removed, and config's history has neither change
- **AND** config and `.troupe/actors/tester.yaml` are as they were before the edit, and the next `troupe sync`
  records nothing

#### Scenario: Rehearsing a drop
- **WHEN** the person runs `troupe config drop <change> --rehearse` instead
- **THEN** it names the changes and event files it would remove, exits with the "would change" code, and removes
  nothing

#### Scenario: A drop no longer safe
- **WHEN** a notice offered a drop, the person then runs `troupe perform tester`, and then `troupe config drop
  <change>`
- **THEN** it is refused with `config.round-trip-kept`, naming the run, and nothing is removed

#### Scenario: A drop that lands before a run's start
- **WHEN** a person runs `troupe perform tester` while a droppable abandoned edit is at the head of config, and a
  `troupe config drop` of it lands after the perform reads config and before it records the run's start
- **THEN** the perform is refused with `events.required-missing` before its runner starts, and no run is recorded

#### Scenario: A change that closes no round trip
- **WHEN** a person runs `troupe config drop` with a change id that closed no abandoned edit
- **THEN** it is refused with `config.no-round-trip`, naming the change

#### Scenario: Keeping a round trip
- **WHEN** a person runs `troupe config keep <change>` after the notice, and then `troupe sync`
- **THEN** the changes stay in history, and the sync doesn't report `config.edit-abandoned` for them

#### Scenario: A keep lives in this clone only
- **WHEN** a person keeps a round trip
- **THEN** the record of it is under `.troupe/local/`, and `git status` shows no new file for it

### Requirement: Sync asks again while a drop is possible
`troupe sync` SHALL report `config.edit-abandoned` again for an abandoned edit that can still be dropped and that the
person hasn't kept. Other commands SHALL report it only when their own sweep records the edit back. An unanswered
abandoned edit SHALL be kept.

#### Scenario: No answer, then another sync
- **WHEN** a sync reported a droppable abandoned edit, the person doesn't answer, and runs `troupe sync` again
- **THEN** the notice is reported again, and nothing is dropped

#### Scenario: Other commands stay quiet
- **WHEN** a sync reported a droppable abandoned edit, and the person runs `troupe config get`
- **THEN** no `config.edit-abandoned` is reported

#### Scenario: Once it can't be dropped, no more asking
- **WHEN** a sync reported a droppable abandoned edit, and the person commits the event files and runs `troupe sync`
- **THEN** no `config.edit-abandoned` is reported, and the changes stay in history

#### Scenario: An unreadable keep record
- **WHEN** troupe's record of kept round trips can't be read, and a person runs `troupe sync`
- **THEN** a `config.kept-unreadable` notice names it, and a droppable abandoned edit is reported again

### Requirement: A hand move with the same values is a rename
When one sweep reads an entity's files as gone (files this clone had at its last sync) and another entity's files of
the same kind as new, and the new entity's values equal the gone one's, it SHALL record one change by the unknown
author renaming the gone entity to the new one, not a removal and an addition. Values SHALL be compared as values.

#### Scenario: An actor moved by hand
- **WHEN** a person runs `git mv .troupe/actors/tester.yaml .troupe/actors/qa.yaml` and the same for `tester.md`,
  then runs `troupe sync`
- **THEN** one change by the `unknown` actor renames `actors.tester` to `actors.qa`, its lineage's `vcs.source` names
  `.troupe/actors/qa.yaml`, and a `config.hand-move-recorded` notice names both names
- **AND** no file is written

#### Scenario: Formatting doesn't count
- **WHEN** a person moves `tester`'s files to `qa`'s names and, in `qa.yaml`, changes a comment, the order of keys and
  the quoting of a string, and drops the `$schema` line
- **THEN** the sweep records the rename, and nothing else

#### Scenario: A runtime moved by hand carries its actors
- **WHEN** `tester` has `runtime: gpu-box`, and a person moves `.troupe/runtimes/gpu-box.yaml` to
  `.troupe/runtimes/gpu.yaml` and runs `troupe sync`
- **THEN** one change by the `unknown` actor renames the runtime and sets `actors.tester.runtime` to `gpu`
- **AND** `.troupe/actors/tester.yaml` is written back with only its `runtime` line changed

#### Scenario: A built-in runtime's file moved
- **WHEN** config sets `runtimes.ollama.model`, and a person moves `.troupe/runtimes/ollama.yaml` to
  `.troupe/runtimes/gpu.yaml`
- **THEN** the sweep records removing `runtimes.ollama` and adding `runtimes.gpu`, and a `config.move-not-detected`
  notice says a built-in runtime's name is never renamed

#### Scenario: Moved and moved back before a sweep
- **WHEN** a person moves `tester`'s files to `qa`'s names and back, then runs `troupe sync`
- **THEN** nothing is recorded

#### Scenario: Moved back after a sweep
- **WHEN** a sweep has recorded `tester` renamed to `qa`, and the person moves the files back to `tester`'s names and
  runs `troupe sync`
- **THEN** one change by the `unknown` actor renames `qa` to `tester`

### Requirement: A hand move with different values is a removal and an addition
When a sweep reads an entity's files as gone and another's of the same kind as new, but their values differ, it SHALL
record removing one and adding the other, as for any deleted and added files, and SHALL say so with a
`config.move-not-detected` notice naming both and `troupe config mv` as the way to keep the history.

#### Scenario: Moved and edited at once
- **WHEN** a person moves `tester`'s files to `qa`'s names and changes the runner in `qa.yaml`, then runs `troupe sync`
- **THEN** the sweep records removing `actors.tester` and adding `actors.qa`
- **AND** a `config.move-not-detected` notice names both, and says to move without editing, or use `troupe config
  mv`, then edit

### Requirement: An ambiguous hand move is refused
When the values of a gone entity equal more than one new entity's, or a new entity's equal more than one gone
entity's, the sweep SHALL be refused with `config.move-ambiguous`, recording nothing. It SHALL name every file
involved, and its fix SHALL name `troupe config mv` for each rename meant.

#### Scenario: Two identical actors moved
- **WHEN** actors `a` and `b` have equal values, and a person moves `a`'s files to `x`'s names and `b`'s to `y`'s
- **THEN** the sweep is refused with `config.move-ambiguous`, naming the four `.yaml` files, and nothing is recorded

#### Scenario: One actor copied to two names
- **WHEN** a person copies `tester`'s files to `qa`'s and `qa2`'s names and deletes `tester`'s
- **THEN** the sweep is refused with `config.move-ambiguous`

### Requirement: Config mv on files already moved records the rename
When a person runs `troupe config mv <kind>.<old> <kind>.<new>` after moving the old entity's files to the new names
by hand, it SHALL record the rename as the person's change and write only what the rename changes (a runtime's
actors). Then the sweep SHALL read the moved files against the renamed entity, and the remaining files as usual.

#### Scenario: The way out of an ambiguous move
- **WHEN** actors `a` and `b` have equal values, a person has moved `a`'s files to `x`'s names and `b`'s to `y`'s, and
  runs `troupe config mv actors.a actors.x`
- **THEN** the person's change renames `a` to `x`, and a change by the `unknown` actor renames `b` to `y`
- **AND** no file is written

#### Scenario: A runtime already moved, then config mv
- **WHEN** `tester` has `runtime: gpu-box`, a person has moved `.troupe/runtimes/gpu-box.yaml` to
  `.troupe/runtimes/gpu.yaml`, and runs `troupe config mv runtimes.gpu-box runtimes.gpu`
- **THEN** the person's change renames the runtime and sets `actors.tester.runtime` to `gpu`, nothing else is recorded,
  and only the `runtime` line of `.troupe/actors/tester.yaml` is written

#### Scenario: Moved and edited, then config mv
- **WHEN** a person has moved `tester`'s files to `qa`'s names and changed the runner in `qa.yaml`, and runs `troupe
  config mv actors.tester actors.qa`
- **THEN** the person's change renames `tester` to `qa`, and then a change by the `unknown` actor sets
  `actors.qa.runner`

### Requirement: A role's file moved by hand is renamed like any entity's
A role's file moved by hand SHALL be read as a rename when its values are unchanged, as for an actor, a runtime or a
flow. A move to or from `director`'s file SHALL instead be read as a removal and an addition, with a
`config.move-not-detected` notice saying the built-in role's name is never renamed.

#### Scenario: A role moved by hand
- **WHEN** a person runs `git mv .troupe/roles/qa.yaml .troupe/roles/quality.yaml`, then `troupe sync`
- **THEN** one change by the `unknown` actor renames `roles.qa` to `roles.quality`, and a `config.hand-move-recorded`
  notice names both names

#### Scenario: director's file moved
- **WHEN** config overrides `roles.director.description`, and a person moves `.troupe/roles/director.yaml` to
  `.troupe/roles/lead.yaml` and runs `troupe sync`
- **THEN** the sweep records removing `roles.director` and declaring `roles.lead`, and a `config.move-not-detected`
  notice says the built-in role's name is never renamed
