# cli Specification

## Purpose

Capability: `cap:cli`

The command-line surface of troupe: a thin client over the core's commands and queries, covering how it is
invoked, how global flags and option values are parsed, how it finds the theatre and loads only what a command
needs, and its perform, rehearsal, diff, accept, discard, config and sync commands.

## Requirements

### Requirement: Version reporting
`troupe --version` SHALL print the installed troupe version and the protocol version it carries to standard output
and exit 0, without needing a theatre, an identity or a running daemon.

#### Scenario: Version outside any theatre
- **WHEN** a user runs `troupe --version` in a directory with no `.troupe/`
- **THEN** standard output contains the installed version string
- **AND** the exit code is 0

#### Scenario: The protocol version
- **WHEN** a user runs `troupe --version` with a troupe that carries protocol 0.2.0
- **THEN** standard output names `protocol 0.2.0` after troupe's own version

### Requirement: Global flags are accepted anywhere
A global flag SHALL have the same effect whether it appears before or after the subcommand name.

#### Scenario: Flag before the subcommand
- **WHEN** a user runs `troupe --version`
- **THEN** the version is printed

#### Scenario: Same flag after a subcommand
- **WHEN** a user runs a subcommand with a global flag placed after the subcommand name
- **THEN** the result is the same as with the flag placed before the subcommand name

### Requirement: Dash-leading values follow the `--` convention
A positional value that begins with `-` SHALL be accepted only after a `--` separator. Without it, the CLI SHALL
treat the value as an option and report a usage error that names the `--` fix. A separator with nothing after it
SHALL change nothing: the line SHALL give the same result as the same line without it.

#### Scenario: Dash-leading value without separator
- **WHEN** a user passes a positional value `-5` without a preceding `--`
- **THEN** the CLI exits with the usage-error code
- **AND** the message names the value and says to put `--` before it

#### Scenario: A separator with nothing after it, once the positionals are filled
- **WHEN** a user runs `troupe status x --json --`
- **THEN** it parses exactly as `troupe status x --json` does, with run `x` and JSON output
- **AND** it is not refused as `usage.invalid`

#### Scenario: A trailing separator never changes the outcome
- **WHEN** a command line that contains no `--` gets one `--` added at its end, after the command
- **THEN** the result is the same as without it: the same parsed arguments, or the same usage error code

#### Scenario: A `--` after the separator is a value
- **WHEN** a user runs `troupe status x -- --`
- **THEN** the second `--` is a positional value, and it fails with `usage.extra-argument`, naming `--`

### Requirement: The theatre is found from the working directory
A command that needs a theatre SHALL use the nearest directory, from the working directory upwards, that contains
`.troupe/`. If there is none, it SHALL fail with `theatre.not-found`, naming the directory it searched from, with a
fix that names `troupe init`, and SHALL NOT create one.

#### Scenario: Run from a subdirectory
- **WHEN** a person runs `troupe status` in `src/` of a project whose root holds `.troupe/`
- **THEN** the project's root is the theatre

#### Scenario: No theatre
- **WHEN** a person runs `troupe perform tester ...` in a directory with no `.troupe/` above it
- **THEN** it fails with `theatre.not-found`, naming that directory
- **AND** the fix names `troupe init`
- **AND** no `.troupe/` is created

### Requirement: Perform shows progress on standard error and the result on standard output
`troupe perform` SHALL write the performance's id at once, then the run id, then each run event and notice as it
happens, to standard error. On success it SHALL write the performance id, the run id and `succeeded` to standard
output. Otherwise standard output SHALL stay empty, and the run's error SHALL be shown on standard error with the run
id.

#### Scenario: Progress while a run is going
- **WHEN** a run is going
- **THEN** standard error shows the performance's id and the actor's name, then the run id, before the first event,
  and a line for each event as it is recorded

#### Scenario: A failed run
- **WHEN** a run ends `failed`
- **THEN** standard output is empty
- **AND** standard error shows the run id, the problem and the fix

### Requirement: Perform names an actor from config
`troupe perform <actor>` SHALL run the actor as config defines it, taking `--direction <text>` (optional) and
`--rehearse`, and no flag that names a runner, options or an effect check. An actor that isn't in config SHALL be
refused with `config.unknown-actor`, naming the actors config has.

#### Scenario: Perform from config
- **WHEN** config defines `tester` with the scripted runner, a script and `expect: ["out/hello.txt"]`, and a person
  runs `troupe perform tester --direction "write the hello file"`
- **THEN** the run uses that runner, script and effect check, with that direction

#### Scenario: An interim flag
- **WHEN** a person runs `troupe perform tester --runner scripted`
- **THEN** it exits with the usage-error code, naming `--runner` as unknown

#### Scenario: An actor that isn't configured
- **WHEN** a person runs `troupe perform nobody`
- **THEN** it fails with `config.unknown-actor`, naming the actors config has

### Requirement: Every command that changes anything can be rehearsed
Every command that records events or writes files SHALL take `--rehearse` (#137). A rehearsal SHALL run the command's
checks, show what the command would record, write or start, and record nothing, write nothing and start nothing.

#### Scenario: Rehearsing a config change
- **WHEN** a person runs `troupe config set actors.tester.runner=claude-code --rehearse`
- **THEN** it shows the change it would record and the files it would write
- **AND** no event is recorded and no file is written

#### Scenario: Rehearsing a perform
- **WHEN** a person runs `troupe perform tester --rehearse`
- **THEN** it shows the actor, runner, stage and effect check it would run, and the character and direction by hash
  and length
- **AND** no runner is started and no event is recorded

### Requirement: A rehearsal's exit code says what it found
A rehearsal SHALL exit 0 when the command would succeed with nothing to do, with the exit code for "would change"
when it would succeed and change something, and with the refusal's own code when it would be refused.

#### Scenario: Files that are out of date
- **WHEN** a person runs `troupe sync --rehearse` and a config file isn't what config would write
- **THEN** it exits with the "would change" code, naming the file

#### Scenario: Files in line
- **WHEN** every config file says what config says
- **THEN** `troupe sync --rehearse` exits 0

#### Scenario: A rehearsal that would be refused
- **WHEN** a config file was left invalid by hand and a person runs `troupe sync --rehearse`
- **THEN** it exits with the code of `config.file-invalid`, naming the file

### Requirement: Diff, accept and discard commands
The CLI SHALL offer `troupe diff <run>`, `troupe accept <run>` and `troupe discard <run>`, each calling the core
through the client protocol and naming the run by id or unique prefix. `troupe diff` SHALL write the diff to standard
output exactly as captured, and SHALL take `--json`. `troupe accept` and `troupe discard` SHALL take `--reason` and
`--rehearse`.

#### Scenario: A diff to pipe
- **WHEN** a person runs `troupe diff <run>` for a run with pending changes
- **THEN** standard output is the captured diff byte for byte, and `git apply --check` accepts it at the base commit

#### Scenario: A diff as JSON
- **WHEN** a person runs `troupe diff <run> --json`
- **THEN** standard output is one JSON document that validates against the `diff` result schema

#### Scenario: Accept
- **WHEN** a person runs `troupe accept <run> --reason "looks right"`
- **THEN** the run's changes are in the working tree, and standard output names the run and the files changed

#### Scenario: Rehearsing an accept
- **WHEN** a person runs `troupe accept <run> --rehearse` and the diff applies cleanly
- **THEN** it exits with the "would change" code and names the files it would change, and nothing changes

#### Scenario: A conflicting accept
- **WHEN** a person runs `troupe accept <run>` and the diff doesn't apply cleanly
- **THEN** it exits non-zero with `run.changes-conflict`, and standard error names the files, the diff's reference,
  the worktree's path, and how to look at the diff with `troupe diff`

### Requirement: Starting troupe loads only what parsing needs
Loading the command line SHALL load only what reading a command line needs: the command table, the parser and error
rendering. The modules that commands use to do their work (schema checking, YAML, the async runtime, package
metadata, the core's command handlers) SHALL load only when a command that uses them runs. Asking for the version,
for help, or making a usage error SHALL load none of them, apart from package metadata for the version.

#### Scenario: Importing the command line
- **WHEN** a fresh interpreter imports troupe's command line and nothing else
- **THEN** none of the named heavy modules is loaded: package metadata, schema checking and its schema registry,
  YAML, the async runtime, the core's command handlers, and the runner effects module

#### Scenario: Asking for help
- **WHEN** a user runs `troupe --help`, or `troupe` with no command
- **THEN** the help is printed as before
- **AND** none of the named heavy modules has been loaded

#### Scenario: A usage error
- **WHEN** a user runs `troupe` with an unknown command or a refused argument
- **THEN** the usage error is reported as before, with the same code and exit code
- **AND** none of the named heavy modules has been loaded

#### Scenario: Asking for the version
- **WHEN** a user runs `troupe --version`
- **THEN** the version line is printed as before
- **AND** of the named heavy modules, only package metadata has been loaded

#### Scenario: The check counts modules, not time
- **WHEN** the check for these scenarios runs on a slow or loaded machine
- **THEN** its outcome depends only on which modules a fresh interpreter loaded, never on how long it took

### Requirement: A command loads only its own handlers
Running a command SHALL load the core's handlers for that command's method and not the handlers of commands in
other families (runs, config, init). A call naming a method troupe doesn't offer SHALL still be refused with
`client.unknown-method`, listing every method troupe offers.

#### Scenario: A run query
- **WHEN** a user runs `troupe status` in a theatre
- **THEN** the status is shown as before
- **AND** the core's config and init handlers have not been loaded

#### Scenario: A config command
- **WHEN** a user runs `troupe config get` in a theatre
- **THEN** the value is shown as before
- **AND** the core's run and init handlers have not been loaded

#### Scenario: An unknown method still lists every method
- **WHEN** a surface calls a method troupe doesn't offer
- **THEN** it is refused with `client.unknown-method`
- **AND** the error lists every method troupe offers, the same list as before

### Requirement: Config and sync commands
The CLI SHALL offer `troupe config set`, `troupe config unset`, `troupe config mv`, `troupe config get`, `troupe
config drop`, `troupe config keep` and `troupe sync`, each calling the core through the client protocol. `troupe config
get` SHALL take `--json`, which writes the query's result exactly in its protocol shape. There SHALL be no `troupe
flush`.

#### Scenario: Config get as JSON
- **WHEN** a person runs `troupe config get --json`
- **THEN** standard output is one JSON document that validates against the `config-get` result schema

#### Scenario: Flush is gone
- **WHEN** a person runs `troupe flush`
- **THEN** it is refused as an unknown command

#### Scenario: Dropping an abandoned edit
- **WHEN** a person runs `troupe config drop <change>` for a droppable abandoned edit
- **THEN** it prints the changes it dropped and the event files it removed, and exits 0

#### Scenario: Keeping an abandoned edit
- **WHEN** a person runs `troupe config keep <change>`
- **THEN** it says the changes are kept and troupe won't ask about them again, and exits 0

#### Scenario: Config mv
- **WHEN** a person runs `troupe config mv actors.tester actors.qa`
- **THEN** standard output says `tester` was renamed `qa`, with the change id and the files written and removed

#### Scenario: Config mv takes two paths
- **WHEN** a person runs `troupe config mv actors.tester`
- **THEN** it is refused as a usage error, saying `config mv` takes the old name and the new one

### Requirement: Perform names the new name of a renamed actor
`troupe perform` on a name config no longer holds because it was renamed SHALL be refused as for any unknown actor,
and its fix SHALL name the actor's current name.

#### Scenario: Performing the old name
- **WHEN** `tester` has been renamed `qa`, and a person runs `troupe perform tester`
- **THEN** it is refused as an unknown actor, and the fix says `tester` was renamed `qa`

### Requirement: Perform says a landing conflict waits, and why it exits 4
When `troupe perform`'s runs succeed and its landing conflicts, its message on standard error SHALL say the runs
succeeded, name the files that conflict and the role the conflict waits for, and say that exit 4 means waiting, not
failure. It SHALL name `troupe accept <performance>`, once the work applies, and `troupe discard <performance>`.

#### Scenario: A landing that conflicts
- **WHEN** a one-actor performance p2 of writer ends `succeeded`, and its changes conflict with the person's
  `NOTES.md`
- **THEN** standard error says `performance p2: the landing conflicts in NOTES.md: troupe accept p2 once it applies,
  or troupe discard p2`
- **AND** it says exit 4 means waiting, not failure, and `troupe perform` exits 4

#### Scenario: A clean landing exits 0
- **WHEN** a one-actor performance of writer ends `succeeded`, and its changes apply cleanly
- **THEN** its changes are in the person's files, unstaged, and `troupe perform` exits 0

### Requirement: Perform says where a worktree run works and what became of its work
`troupe perform` SHALL show, on standard error before the first event, the workspace of a worktree run with its
path. A rehearsal SHALL show the workspace it would use. At a performance's end, the CLI SHALL say what became of its
work: landed, naming the files; conflicting at the landing, naming the files and how to settle it; or pending,
naming how to see, accept or discard it.

#### Scenario: The end of a worktree run
- **WHEN** a worktree run ends `failed` with changes
- **THEN** standard error names the worktree and the commands `troupe diff`, `troupe accept` and `troupe discard` for
  the run

#### Scenario: The end of a run that landed
- **WHEN** a worktree run ends `succeeded` and the landing check applies its changes to `src/a.txt` cleanly
- **THEN** standard error says its changes landed, naming `src/a.txt`

#### Scenario: The end of a run whose landing conflicts
- **WHEN** a worktree run's landing conflicts in `src/a.txt`
- **THEN** standard error says the landing conflicts in `src/a.txt`, names the worktree, and names `troupe diff`,
  `troupe accept` and `troupe discard` for the performance

#### Scenario: Rehearsing a worktree perform
- **WHEN** a person runs `troupe perform tester --rehearse` for an actor whose workspace is `worktree`
- **THEN** it shows workspace `worktree` and the base commit it would use
- **AND** no worktree is made

### Requirement: troupe approve and troupe reject say what replaced them
Until 1.0, `troupe approve` and `troupe reject`, with any arguments, SHALL be refused with `cli.removed`, exit 2,
without calling the core, recording nothing. The problem SHALL say the command went in 0.8.0 because an approval is a
flow's step now, and the fix SHALL name `troupe answer`, `troupe accept` and `troupe discard`. Its details SHALL name
the command. No other command SHALL be refused with `cli.removed`.

#### Scenario: Approving
- **WHEN** a person runs `troupe approve p2 --reason "fine"`
- **THEN** it exits 2 with `cli.removed`: "troupe approve went in 0.8.0: an approval is a flow's step now"
- **AND** its fix says to answer the step's question with `troupe answer`, or settle held work with `troupe accept`
  or `troupe discard`, and nothing is recorded

#### Scenario: Rejecting
- **WHEN** a person runs `troupe reject p2`
- **THEN** it exits 2 with `cli.removed`, naming `reject` in its problem and its details, with the same fix

#### Scenario: The error's details
- **WHEN** `troupe approve` is refused
- **THEN** the error's code is `cli.removed` and its details are `{"command": "approve"}`
