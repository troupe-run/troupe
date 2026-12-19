# Config

A theatre's config is events: one `Config.Changed` per command that changes it, and one per config file a person
edited, which the sweep before each command records (#119), in one stream per theatre, merged across branches. The
files under `.troupe/` are a projection that troupe writes, and reads back for a person's edits. This page describes
config as built by the `config-model` change (#60), the `hand-edit-sweep` change (#119) and the `config-mv` change
(#138, renames); the decisions behind it
are #5 (net change at command boundaries), #6 (layout), #7 (schemas), #135 (values are never merged inside), #136
(config history) and #137 (`--rehearse`).

## Events

- **One stream per theatre**, with the same id everywhere (`troupe.core.config.aggregate.STREAM`).
- **`Config.Changed`** holds `changes`, one entry per value the command changed, and `files`, every config file it
  wrote (with the hash of the bytes) or removed (with none). Its payload schema is
  [`events/config-changed.schema.json`](../protocol/schemas/events/config-changed.schema.json).
- **An entry** is `{"path": [...keys], "before": "sha256:...", "after": value}`. `before` is the SHA-256 of the old
  value's canonical JSON, absent when there was none; `after` is the new value, absent when it was removed, and never
  an object, since an object is a group of values (#135). Removing a group is one entry addressed to it.
- **A rename** is one entry, `{"path": [kind, new], "renamedFrom": [kind, old], "before": <the group's hash>}`, with no
  `after`: a whole actor, runtime, flow, role or person moves to the new name (#138). A runtime's rename also sets
  `runtime` on each actor that names it, an actor's rename sets the steps of each flow that names it, and a role's
  rename sets the `roles` of each person who holds it, as ordinary entries in the same change. No other entry in a
  change touches the names a rename moves between, so `changes.apply` applies it where it stands in the list.
- **`Config.Settled`** ends a fork in the config stream, recorded with the first change after a merge, in the same
  batch ([`events/config-settled.schema.json`](../protocol/schemas/events/config-settled.schema.json)).

`troupe.core.config.changes` builds entries from a command's operations (and a path changed twice in one command
records its net change); `troupe.core.config.kinds` checks config before a change is recorded.

## The merge

Config is worked out from the stream's whole history, both sides of every fork, never with the library's `load`
(`troupe.core.config.merge`):

- **Points and latest writes.** Each path an entry names is a point; the writes that cover it are the entries at it
  or at a group above it; its latest writes are those no later covering write follows.
- **Each line's net change.** A latest write's line is the covering writes behind it that the other latest writes
  don't descend from. A line whose writes are all at the point, and end where they began, drops out. When a line
  starts with concurrent writes (a fork joined inside it), it drops out only if every one of them starts from where
  it ends. Lines left that leave the point differently conflict, as whole changes.
- **Validation.** A merged config that breaks a rule is a conflict between the changes since the split that
  touched what broke it, for an actor with no conflict already.
- **Replay.** Config is every entry replayed in the history's order, leaving out the lines that dropped out and both
  sides of every conflict. Where that leaves out every latest write of a point, the writes beneath them are contested
  by the same rule, until one is left or a line stays in, so the order events arrived in never decides a value
  ([#190](https://github.com/troupe-run/troupe/issues/190)). Only the first contest's conflict is reported. A
  settling event is read as a join, never for its state.
- **Contests until nothing changes.** A write one point's contest leaves out can cover other points too (a group's
  removal), so a point whose covering writes lost one is contested again, until nothing changes. Otherwise two
  concurrent writes beneath it would replay in arrival order (#503).
- **Entities** (`troupe.core.config.entities`, config-mv design D2, D3). A write names an entity, not just a name. Each
  event's view maps names to keys: with one parent, the parent's view after its own entries; at a join, worked out
  from the join's history. A key is the name its entity was born with, plus how many renames had freed that name in
  the writing event's history, so with no renames every key is its name and the merge is exactly what it was
  (`tests/merge_oracle.py` pins that). The contests above run on entity paths. Each key's name is contested by the
  same rule, from its births, renames and removals. Two renames, or a rename and a removal, conflict. So does a
  clash: two keys given one name at once, whose renames are then left out. Each key is shown under its name at the
  end, and `Merged.names` says what a name at an earlier config version is called now, for runs (`tester (now qa)`).

Any conflict blocks every use of config but `config get`, until one change that sets or unsets every conflicting
value resolves it (`troupe.core.config.stream`). Reads record nothing.

## The sweep

Every command that uses config syncs first (`troupe.core.config.syncing`, the handler): holding the config files'
lock for the whole command, a rehearsal's included, it sweeps the config files (`troupe.core.config.sweep`), and the
config decider (`troupe.core.config.deciding`) decides the one batch: `Settled` when the stream has forked, each
meaningful hand edit by the unknown author, then the command's own change, or a refusal. Then the handler writes the
files ([commands.md](commands.md) has the shape; config-decider design D1 to D7). A rehearsal runs every check,
the store's included, and writes nothing. The sweep classifies each config path in this order (hand-edit-sweep
design D3):

| On disk | Then |
|---|---|
| A staged write a recorded change vouches for | finished, never read as an edit |
| Exactly what config renders | in line: not read or parsed |
| A merge git made only from versions troupe wrote, still as git made it (a clean merge's bytes, or a conflicted file with any marker line left) | not read: the merge rules below apply |
| Conflict markers otherwise | not read: refused when the files are written |
| Absent, and this clone had it at its last sync (`.troupe/local/config/present.json`) | a removal: the character, or with both files the actor, or the runtime |
| Absent, and this clone never had it | not read: written again from config |
| Anything else, an older version troupe wrote included | read (`troupe.core.config.reading`), and its values compared with config's |

Before working edits out, the sweep pairs hand moves (`troupe.core.config.moves.pair_moves`, config-mv design D6):
an entity whose files are all removals, and an entity config doesn't hold whose files were read, are a rename when
their values are equal (the whole group's hash, so formatting never counts). A value that matches more than one on
either side is refused (`config.move-ambiguous`); a pair naming a built-in runtime, a source or `director`, and
entities left unpaired, stay
a removal and an addition, with `config.move-not-detected`. Each pair is one `Config.Changed` holding the rename,
sourced from the new main file. A `config mv` whose files a person already moved records its rename first and sweeps
against the config it leaves (design D5), counting a file whose values are what config held for it before the rename
as in line: a runtime's actors still name the old runtime, however they're formatted, so they're written back
surgically and record nothing.

Each file whose values differ is one `Config.Changed` by the explicit `unknown` actor, `via: file`, with the file and
its hashes in `vcs.source`; one sweep's changes share a change id of their own. Comments, order and formatting are
never a change. A file that doesn't parse, can be read more than one way, holds no values, or breaks a rule `config
set` checks is refused with `config.file-invalid`, and nothing from any file is recorded; `troupe sync --force`
replaces such a file with what config says, keeping a copy. While config has conflicts, the sweep's changes and the
command's own are recorded together only if they set every conflicting value, each one a hand edit resolves is named
in `config.conflict-resolved`, and `config get` records nothing short of that (`config.hand-edit-unrecorded`).

## Abandoned edits

`troupe.core.config.abandoned` finds the round trip a sweep closes, after it's recorded (abandoned-edits design D1
to D7). For each of the sweep's edits, it takes the part of config the file owns (an actor's fields, its character,
the whole actor when both files went, or a runtime), and replays the config stream's tail since its last settle. If
that part is back to what it was before an earlier event, the latest such event starts the round trip, which ends at
the sweep's last edit. One sweep's round trips are one. It compares values only and never asks git, so a stash
looks like any restore (#1).

A round trip can be dropped only while it's the tail of the stream and alone in its event files. `blocked` names the
first reason it can't, in this order: `changes-more` (an event in it changes a value outside its files), `built-on`
(a later config event follows it), `run` (a `Run.Started` names one of its events among its config heads, or perform
is about to start one), `committed` and `shares-segment` (the store's `droppable`). The command whose sweep closed
it reports `config.edit-abandoned`; `troupe sync` reports it again while the round trip at the stream's head can
still be dropped. `config-drop` holds the config files' lock and calls the store's `drop`, whose check, run under
the store's lock, looks again for runs and later changes ([event-store.md](event-store.md#visibility-and-abandoned-edits)).
`config-keep` adds the closing change id to `.troupe/local/config/kept.json`, clone-local; an unreadable record
counts as none kept (`config.kept-unreadable`).

## Files

`troupe.core.config.projection` renders each actor to `actors/<name>.yaml` (its schema named twice, at troupe.run
by major version; every field of the actor schema that config sets, the character excepted, in the schema's order
(`FIELD_ORDER`, which a test holds to the schema); groups' keys sorted; strings quoted so YAML 1.1 and 1.2 read them
the same) and `actors/<name>.md` (the character's text exactly). Before replacing or removing a file it checks the
file is troupe's:

| On disk | Then |
|---|---|
| What troupe would write now | nothing to do |
| A file the sweep read (a person's) | written back surgically (`troupe.core.config.writeback`): only the changed values, every other line byte for byte |
| A hash a `Config.Changed` recorded for that path, or this clone's record of files troupe wrote with no event (`.troupe/local/config/written.jsonl`) | written again, with `config.file-rewritten` |
| Nothing, and this clone never had it | written again, with `config.file-rewritten` |
| A file git merged (conflicted, or cleanly in the merge in progress or HEAD's merge commit) from versions troupe recorded | written again from the merged config by `troupe sync`, or by the `config set` whose change writes it or resolves config's conflicts, its bytes kept first, with `config.merge-rewritten`; refused by any other command, naming `troupe sync`. With `mark_merges_resolved` on, a conflicted one is also marked resolved in git's index |
| Anything else | refused with `config.file-not-troupes`, unless `--force`, which keeps its bytes in the artifact store |

A change stages each new file beside its target (`.<name>.troupe~`), checks every file it will replace is still what
the sweep read, records the event with the files' hashes, then moves them into place with an atomic replace, all
under the lock in `.troupe/local/config/`. The store checks the batch before anything is staged. A file that changed
before the record refuses the command (`config.file-changing`); one that changed after it is left as it is, and
`config.write-unfinished` says so. A staged file an event vouches for is a write a crash cut short, and the next sync
finishes it; one no event vouches for is removed.

### Files git merged

git merges the files under `.troupe/actors/` as text, so a merge can leave one conflicted, or merge two versions of
it cleanly into text troupe never wrote. The VCS port's `merge_sides_under` says which versions a merge combined
into each path, and config uses that to decide whether nothing a person wrote can be in the file
(config-projection-conflicts design D2 to D4). The git adapter (`troupe_vcs_git.merges`) reads:

- **a conflicted path** from the index's stages, ours (2) and theirs (3), whatever left it unmerged: a merge, a
  rebase, a cherry-pick, a revert or a stash pop;
- **a clean merge** only in the merge in progress (`MERGE_HEAD`) or in HEAD when it's a merge of two parents, and
  only for paths whose merged blob differs from both parents'. `git merge-tree --write-tree` on the two parents
  must give that blob, with no conflict.

It uses `merge-tree` rather than `merge-file` on the base and both sides because `merge-tree` redoes the merge with
the strategy git used (ort) and the person's merge settings, handles several merge bases as the merge did, and needs
git 2.38. Matching ort with `merge-file` needs `--diff-algorithm`, which arrived in git 2.44, and Apple's bundled
git is older. A merge edited before it was committed, or made with options `merge-tree` didn't get, doesn't
reproduce, so it's refused as a hand edit is. The files adapter reports no merges.

### Marking a merged file resolved

With the setting `mark_merges_resolved` on, and policy's `allow_mark_merges_resolved` not forbidding it, a command
that writes or removes a config file git's index holds unmerged, and whose every side is a version troupe wrote,
marks it resolved through the VCS port's `mark_resolved` (mark-config-resolved design D3 to D6). That's a
recognised conflicted file, or one already a version troupe wrote (after `git checkout --ours`) that troupe rewrites.
It's never a clean merge's file, a file forced past with `--force`, or an unmerged file troupe didn't need to write.

The git adapter reads the path's unmerged entries again and goes on only when they're exactly those its sides were
read from (`MergeSides.index`, opaque to core). It stores troupe's bytes with `hash-object -w --path`, never the
working file, and gives the path one stage-0 entry, or drops every stage of a removed file, in one
`update-index -z --index-info`. `--index-info` reads paths from the repository's top, whatever directory git runs
in, so they carry the theatre's prefix. A path whose index moved is left alone (`index-changed`), and a git failure
(`failed`) leaves the file written and kept. `config.merge-rewritten` says which happened (`resolved`,
`unresolved`), and a rehearsal reports `resolve` on each file without touching the index. The files adapter marks
nothing (`no-index`).

## Settings

A setting is a person's preference, which policy bounds. troupe reads every setting that isn't policy through one
seam, `troupe.core.settings` (spec: settings), shaped like policy's (`troupe.core.policy`, see
[runs.md](runs.md#policy)): each setting has its default in `troupe.core.defaults`, and each value read says where it
came from (`env` or `default`). Nothing else reads a setting, and no request carries one.

| Setting | Default | What it does |
|---|---|---|
| `mark_merges_resolved` | `false` | Marks a config file troupe rewrote from a conflicted merge of its own versions resolved in git's index |
| `runner_env` | none | The pass-through list for an actor whose own `env` and the theatre's `env` are absent: comma-separated names, spaces trimmed; `settings.invalid-value` for an empty item, a malformed name (shown by its place, never its text) or a name twice ignoring case (env-passthrough design D2) |

**Setting one, for now.** Until policy files and house config bring levels (#71, #2), the only source above the
default is the environment: `TROUPE_SETTING_` and the setting's name in capitals. The value must be exactly `true` or
`false` (for a flag). Anything else fails the command with `settings.invalid-value` and never falls back to the default; unset or
empty means the default.

Its default, in `troupe.core.defaults`:

| Setting | Default | What it is |
|---|---|---|
| `MARK_MERGES_RESOLVED` | false | The setting `mark_merges_resolved`, when nothing sets it |

## Runtimes

A runtime is a service a runner talks to, named once in config (`runtimes.<name>`, spec: runtimes) and resolved by
`troupe.core.runtimes`: troupe's built-in runtimes (`RUNTIMES` in `troupe.core.defaults`: `openai`, `anthropic`,
`ollama` and `mistralrs`), then the theatre's config field by field, then the session's environment
(`TROUPE_RUNTIME_<NAME>_ENDPOINT`, `_MODEL`, `_CREDENTIAL_ENV` and `_ENGINE`, the name in capitals with `-` as
`_`). Each value resolved carries its source (`default`, `theatre`, `env`, or `actor` for an actor's model), and
`troupe config get --resolved` shows them. A run's model is the actor's `model` when it sets one, else the runtime's resolved model, so
an actor's model beats `TROUPE_RUNTIME_<NAME>_MODEL` (`run_model`; spec: runtimes, "The run's model comes from the
actor, the environment, then the runtime"). An unset or empty variable is absent; one that's set but malformed is
`runtime.invalid-value`.

An **in-process runtime** (`IN_PROCESS_RUNTIMES` in `troupe.core.defaults`: `mistralrs`) is one whose runner loads the
model in its own process. It takes no endpoint: one in the theatre's config is `config.invalid`, and a
`TROUPE_RUNTIME_<NAME>_ENDPOINT` variable for it is `runtime.invalid-value`, refused for being set at all. Only a
built-in runtime can be in-process.

A runtime may **price** its models: `runtimes.<name>.prices`, by the model's name exactly as a run names it, each
with `input` and `output` and optionally `cacheRead` and `cacheWrite`, in US dollars per million tokens
([`runtime.schema.json`](../protocol/schemas/runtime.schema.json), `$defs/price`). Only the theatre's config sets a
price: troupe has no built-in prices, and no variable sets one. A run whose model has a price gets it in `run/start`,
and a runner whose service reports no cost estimates one from it
([runners.md](runners.md#cost-reported-or-estimated)). The person's guide is
[Runtimes](../docs/stagecraft/runtimes.md).

**Whether a runtime fits** an actor's runner is judged from the runtime's fields and the runner's
`troupe.core.interim.RuntimeFit` ([runners.md](runners.md#the-runtime-and-its-credential)), in config and again at
perform with the person's environment applied. `runtime.unfit` names one or more of these reasons:

| Reason | The runtime |
|---|---|
| `built-in` | Is another runner's built-in runtime, and the actor's runner has a built-in of its own |
| `credential` | Has a credential, and the runner sends none |
| `endpoint-missing` | Has no endpoint (it's in-process), and the runner talks to a service |
| `endpoint-unwanted` | Has an endpoint, and the runner loads its model in its own process |
| `endpoint-path` | Has an endpoint with a path, and the runner adds its API's own path |
| `endpoint-no-path` | Has an endpoint with no path, and the runner's requests go below one, such as `/v1` |
| `endpoint-version` | Has an endpoint ending in `/v1`, and the runner adds `/v1` itself |

A credential is only ever the **name** of the variable that holds it. perform reads the value when a run starts and
gives it to the runner as `TROUPE_RUNTIME_CREDENTIAL`, and the run host masks it as `[credential]` in everything it
keeps from the run (`troupe.core.masking`). Accepted for now, and recorded in the design: the theatre's config, which
is committed, chooses both the endpoint a credential goes to and the variable that's sent. Policy will limit both.

Its limit, in `troupe.core.defaults`:

| Setting | Default | What it is |
|---|---|---|
| `CREDENTIAL_MIN_BYTES` | 8 | The shortest credential a run may send: a shorter one would match ordinary text, so it can't be masked safely |
| `RUNNER_ENV_MIN_BYTES` | 8 | The shortest value a variable an actor passes through may have, for the same reason: troupe masks it as it masks the credential |
| `RUNNER_ENV_MAX_NAMES` | 64 | The most variables one pass-through list may name: the actor and theatre schemas' `env` `maxItems` |

The sweep's limits, in `troupe.core.defaults` (hand-edit-sweep design D4):

| Setting | Default | What it is |
|---|---|---|
| `CONFIG_READ_ATTEMPTS` | 3 | How many times the sweep reads a config file that changes while it's read, before `config.file-changing` |
| `CONFIG_READ_RETRY_SECONDS` | 0.05 | How long the sweep waits before reading a changing file again |

## Signal sources

A signal source is a plugin troupe asks whether something outside it has happened, named in config (`sources.<name>`,
spec: sources); [sources.md](sources.md) has its contract. `troupe.core.sources` resolves one: troupe's built-in
sources (`SOURCES` in `troupe.core.defaults`: `github`), then the theatre's config field by field, then the session's
environment (`TROUPE_SOURCE_<NAME>_ENDPOINT`, `_CREDENTIAL_ENV` and `_CREDENTIAL_LOGIN`), each value with its source.
A source's credential is read when it's checked: the named variable, else `gh auth token --hostname` for the
endpoint's host, else none. The host (`troupe.core.sources.host`) gives it to the source only as
`TROUPE_SOURCE_CREDENTIAL`, and masks it in everything it keeps.

The source host's limits, in `troupe.core.defaults` (signal-sources design D8):

| Setting | Default | What it is |
|---|---|---|
| `SOURCE_START_TIMEOUT_SECONDS` | 30 | How long a source has to answer `initialize` once it's started |
| `SOURCE_CHECK_TIMEOUT_SECONDS` | 60 | How long a source has to answer one `source/check` |
| `SOURCE_SHUTDOWN_TIMEOUT_SECONDS` | 10 | How long a source has to answer `shutdown` and exit before troupe stops it |
| `SOURCE_MAX_MESSAGE_BYTES` | 1048576 | The longest line troupe reads from a source |
| `SOURCE_GH_TIMEOUT_SECONDS` | 10 | How long `gh auth token` has to print a source's credential |

## Roles

A role is a job in the theatre's process that questions and approvals are addressed to, declared in config as
`roles.<name>` with a required `description` (spec: roles; roles-config design D1 to D3). Its file is
`.troupe/roles/<name>.yaml`, and its schema, `config/role.schema.json`, holds only the description: nothing in a role
says who may hold it, a person or an agent (#839). `troupe.core.config.role_checks` refuses a missing or blank
description at `roles.<name>.description`, and `troupe`, which is troupe's own automatic approver.

`troupe.core.roles` is how the rest of troupe reads them. `declared(config)` gives every declared role, in name
order, as `Role(name, description, built_in)`: the built-in `director`, with config's description where
`roles.director.description` overrides `BUILT_IN[DIRECTOR]`, and each role config declares with a description.
`names(config)` gives the same names, for messages that name the roles there are. Both take a config tree, as
`kinds.problems` receives it, and never raise on a malformed one, so another kind's check can call them. `DIRECTOR`
and `TROUPE` are its constants, which `troupe.core.gates` takes. A role is renamed like an actor (`config mv`, or a
hand move); `director` is never renamed to or from (`config.move-built-in`, naming the `role`).

A question's `to` names a declared role, held or not (questions-to-roles design D1). The schemas say only that it's a
role's name, and never `troupe`; whether it's declared is a whole-config check. `troupe.core.config.question_roles`
checks the theatre's and each actor's `questions.to`, and `kinds.problems` passes `names(config)` to the flows' check,
so an `ask` step's `with.to` is checked by the same `questions.problems` the SDK and a paused run use. Each such
problem relates to `("roles", <name>)`, so a branch that removes a role the other branch's `to` names conflicts, and
unsetting a role a `to` still names is refused at that `to`. A role's rename carries every `to` that names it, the
theatre's, each actor's and each `ask` step's, after the rename entry (`changes._role_references`, design D5). At a
performance's start, `plan.Asking.roles` keeps the declared roles, and `tools.pausing_tool("ask", roles)` offers
them to the agent as `to`'s enum, with each role's description in the tool's (D3); the host re-checks a paused call
against the roles it offered (`PausingTool.roles()`, D4).

An actor's and a flow step's `approvers` name `troupe` or a declared role (spec: actors; gates-to-roles design D1,
D2). `troupe.core.gates.approvers_problems` holds the rules, given `names(config)`; `troupe.core.config.approver_checks`
turns each into a problem at its path, with each undeclared role's `roles.<name>` in `related`, so a merge where one
line removes a role and the other names it is a conflict. No rule asks who holds a role. A role's rename carries every
approvers list naming it too, in the same pass as its `to`s: a flow's steps get one entry (`changes._role_references`).
A rename on one line and a new reference to the old name on another are a conflict, since a rename counts as touching
both names (rename-reference-conflict design).

## People

A person is someone who works in the theatre, declared in config as `people.<handle>` with `emails` and `roles`
(spec: people; people-config design D1 to D6). Their file is `.troupe/people/<handle>.yaml`, with the schema
`config/person.schema.json`. The handle is their name in config; troupe never matches an identity against it.
`troupe.core.config.person_checks` refuses a value in `emails` that isn't an email (`is_email`: one `@`, something on
each side, no white space), naming it, since only an email identifies a person (#44); an email listed twice, in one
person or across two, compared with `str.casefold`; and a role that isn't declared, checked against
`troupe.core.roles.names` on the config a change would make, so a role can't be unset while someone holds it. Nothing
is refused for want of a holder: roles are advisory. A person with no emails gets the `config.person-unmatched`
notice from the change that touched them. A person is renamed like an actor, and a role's rename carries the people
who hold it.

`troupe.core.people` is how the rest of troupe reads them, beside `troupe.core.roles`: `declared(config)` gives every
person in handle order as `Person(handle, emails, roles)`; `person_for(config, identity)` gives the handle whose
emails hold an identity's raw value (`Identity.id`), compared with `str.casefold`, or `None` for an identity nobody
lists or that isn't an email (an OS login); and `holders(config, role)` gives the handles holding a role. They take a
config tree and never raise on a malformed one. `person_for` takes the identity's value, not the `Identity`, so
nothing in the lookup depends on the actor's kind.

Every email in `.troupe/people/` is visible to anyone who can read the repository; the user docs say so and recommend
a host's no-reply address ([Configure roles and people](../docs/stagecraft/configure-roles.md)).

## Notices and errors

| Code | When |
|---|---|
| `config.invalid` | A change would make config break a rule: an unknown field, an option its runner doesn't define, a missing effect check, a bad name. Names the path and the rule, never the value refused; for a value given as JSON or YAML that can't be read, `details` also hold the `line` and `column` where reading failed |
| `config.path-malformed` | A config path typed in a command can't be read: an unclosed `[`, an escape other than `\]` or `\\` inside brackets, a backslash outside them, an empty key, text straight after a `]`, a dot before a `[` (`a.[b]`), a stray `]`, or an `=` outside brackets anywhere but `config set`'s `<path>=<value>` (`config unset a=b`). Names the text up to the character where reading failed (or up to the `[` of a bracket it failed inside), that character's position and the rule |
| `config.conflict` | Branches' config changes conflict, so config can't be used until they're resolved |
| `config.file-not-troupes` | A config file isn't one troupe wrote, so it won't be replaced. A conflicted file with a side troupe didn't write names that side and the side to take; a file git merged from troupe's versions, met by a command other than `troupe sync` or the `config set` that writes it, names `troupe sync` |
| `config.unknown-file` | A file in a config directory matches no kind of config file |
| `settings.invalid-value` | A setting variable is set to a value its setting doesn't accept: other than `true` or `false` for a flag, or, for `runner_env`, an empty item, a malformed name (shown by its place, never its text), a name twice ignoring case, or more than 64 names |
| `config.local-malformed` | This clone's record of the files troupe wrote with no event has a malformed line before its last |
| `config.file-invalid` | A config file can't be read as config: it doesn't parse, uses an anchor, alias, tag or merge key, holds a null, a date or a number JSON can't hold, names another kind's schema, breaks a rule `config set` checks, or is present with no values (the mid-save guard: delete the file to remove what it held). `details` hold the `file`, the `rule`, and where known the `line`, `column` and config `path`; never the value. Nothing from any file is recorded |
| `config.file-changing` | A config file changed while the sweep read it (after `CONFIG_READ_ATTEMPTS` reads), or between the sweep and the write. Names the file |
| `config.write-back-failed` | Writing a change into a file a person formatted wouldn't read back as exactly what config holds, so nothing was written or recorded. Says that `troupe sync --force` writes the file whole, keeping a copy |
| `runner.not-installed` | A change sets or unsets something under an actor whose runner troupe knows but isn't installed here, so its options can't be checked. Names the actor's runner path and the `troupe-run[<runner>]` extra; other changes and merges leave that actor's options unchecked instead ([runs.md](runs.md#notices-and-errors) has the same code at perform) |
| `schemas.plugin-missing` | A plugin's package is installed but ships no schemas, or a plugin outside troupe's runner table isn't installed |
| `config.file-rewritten` | (notice) A config file troupe wrote was missing or older, and was written again |
| `config.merge-rewritten` | (notice) A config file git merged from versions troupe wrote was written again from the merged config, its bytes kept first. Says whether troupe marked it resolved in git, and if not, why not and to `git add` it |
| `config.write-unfinished` | (notice) A change was recorded, but writing its files stopped part way: a file changed after the record (`config.file-changing`), or troupe couldn't replace it. Names the `cause` and, where known, the `file`; the file is left as it is, and `troupe sync` finishes the write (config-decider design D5) |
| `config.hand-edit-recorded` | (notice) The sweep recorded a person's edit to a config file, by the unknown author. Names the file, the number of values and the change id; in a rehearsal, says it would |
| `config.conflict-resolved` | (notice) A hand edit resolved a config conflict. Names the path, the file, the value taken (or that it was unset) and the conflicting changes, so nothing is resolved unseen |
| `config.hand-edit-unrecorded` | (notice) `config get` found hand edits that leave config's conflicts unresolved, so it recorded nothing. Names the files and the paths left |
| `config.edit-abandoned` | (notice) A sweep put a config file's values back to what they were before earlier changes. Names the closing change id, the files and the round trip's changes, and whether `troupe config drop` can remove them; if not, the `reason` and what blocks it |
| `config.kept-unreadable` | (notice) This clone's record of the abandoned edits a person kept can't be read, so troupe may ask about one again |
| `config.no-round-trip` | `config drop` or `config keep` named a change that put no file back. Names the change |
| `config.round-trip-kept` | `config drop` was refused: the round trip can't be dropped. Names the change, the `reason` and what blocks it; nothing is removed |
| `runtime.invalid-value` | A `TROUPE_RUNTIME_` variable is set to something its field doesn't accept. Names the variable and what's accepted, never the value |
| `runtime.no-model` | Nothing sets the model for a run on a runtime. Names the actor's, the runtime's and the variable's places to set one |
| `runtime.credential-unset` | A run's runtime reads its credential from a variable that isn't set. Names the runtime and the variable, or `namedBy`, the `TROUPE_RUNTIME_` variable that named it, never the name it holds |
| `runtime.credential-malformed` | A run's credential holds a character a request header can't carry (anything but visible ASCII), such as a line ending from a file or a letter outside ASCII. Names the runtime and the variable (or `namedBy`, as for `runtime.credential-unset`), never the value |
| `runtime.credential-too-short` | A run's credential is shorter than `CREDENTIAL_MIN_BYTES`. Names the variable (or `namedBy`, as for `runtime.credential-unset`), never the value |
| `runtime.insecure-endpoint` | A run would send its credential over plain HTTP to a host that isn't a loopback address |
| `runtime.unfit` | The run's runtime, as it resolves with the person's environment, doesn't fit the actor's runner (`troupe.core.interim.RuntimeFit`). Names the reasons, where each value came from (never the value), and the runtimes that fit. Judged before the model and the credential |
| `source.unknown` | A source troupe doesn't know was named. Names the sources it knows |
| `source.not-installed` | A source's package or command can't be found. Names the source and its package |
| `source.invalid-value` | A `TROUPE_SOURCE_` variable is set to something its field doesn't accept. Names the variable and what's accepted, never the value |
| `source.credential-invalid` | A source's credential, from its variable or the `gh` login, can't be sent in a header. Names where it came from, never the value; never falls through to the next place |
| `source.insecure-endpoint` | A source with a credential would talk plain HTTP to a host that isn't a loopback address |
| `source.no-remote` | A check names no repository and the theatre has no `origin` remote |
| `source.timeout` | `gh` or a source passed a step's limit and was stopped. Names the step and the limit |
| `source.protocol-violation` | A source sent something the source contract doesn't allow. Names what was wrong |
| `source.refused` | A source answered with one of the contract's errors, carried masked in `details.error` |
| `config.not-resolvable` | `config get --resolved` was given a path that isn't `runtimes` or `runtimes.<name>` |
| `config.version-unknown` | A command needed config as at a recorded version (a waiting flow's start) the config stream doesn't hold |
| `config.waiting` | (notice) Another troupe command is writing config files, and this one is waiting |
| `config.move-not-entity` | `config mv` was given something other than two whole actors, runtimes, flows, roles or people of one kind: a value path, another kind, or two kinds. `details` hold `path`, `from` and the `rule` |
| `config.move-built-in` | `config mv` names a built-in runtime, or the built-in role `director`, as the source or the target. Names the runtime or the role |
| `config.move-source-missing` | `config mv`'s source isn't in config (after the sweep) |
| `config.move-target-exists` | `config mv`'s target is already in config. There's no option to overwrite it |
| `config.move-ambiguous` | The sweep found files moved by hand whose values match more than one entity on either side. Names every `.yaml` involved, records nothing, and says to name each rename with `config mv` |
| `config.hand-move-recorded` | (notice) The sweep recorded files a person moved as a rename, by the unknown author. Names the main file, the old and new names and the change id; in a rehearsal, says it would |
| `config.move-not-detected` | (notice) Files a person moved were read as a removal and an addition, because their values differ or a built-in runtime's, source's or role's name is involved. Names both, and says `config mv` keeps the history |
| `config.person-unmatched` | (notice) A change left a person with no emails, so nobody acting can be matched to them. Names the person in `details.person` |
