# cli Specification

## Purpose

Capability: `cap:cli`

The command-line surface of troupe: a thin client over the core's commands and queries, covering how it is
invoked, how global flags are parsed, and how results and errors are rendered and reported through exit codes.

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

### Requirement: Errors are rendered from structured data
Every error SHALL originate as structured data with a problem, an optional path, and a fix. The CLI SHALL render it
to standard error, write nothing to standard output, and exit non-zero. The structured shape SHALL be defined once,
in the language-neutral protocol, so other surfaces can render the same error their own way.

#### Scenario: An error names the problem and the fix
- **WHEN** a command fails
- **THEN** standard error contains the problem and the fix
- **AND** it contains the path when the error concerns a file or directory
- **AND** standard output is empty
- **AND** the exit code is non-zero

#### Scenario: Error data matches the protocol schema
- **WHEN** any error the CLI can produce is serialised as data
- **THEN** it validates against the protocol's error schema, including the details schema for its code

### Requirement: Usage errors and unknown commands
A usage error SHALL exit with code 2. An unknown subcommand or flag SHALL be reported as a usage error that names
what was not recognised and, where one exists, the closest valid alternative.

#### Scenario: Unknown subcommand with a near match
- **WHEN** a user runs `troupe verison`
- **THEN** the exit code is 2
- **AND** the message names `verison` as unknown and suggests `--version`

#### Scenario: Unknown flag
- **WHEN** a user passes a flag the CLI does not define
- **THEN** the exit code is 2
- **AND** the message names the flag

#### Scenario: Unknown flag after a command
- **WHEN** a user runs `troupe status --bogus`
- **THEN** the exit code is 2
- **AND** the message names `--bogus` and `troupe status`
- **AND** the fix, when there is no near match, points at `troupe status --help`

#### Scenario: A separator before any command
- **WHEN** a user runs `troupe -- echo x`, with `--` before the command
- **THEN** the exit code is 2
- **AND** the message says `--` comes before any command, and the fix says to put the command first

#### Scenario: An empty argument where the command goes
- **WHEN** a user runs `troupe '' status`
- **THEN** the exit code is 2
- **AND** the error says an empty argument is not a troupe command, and validates against the protocol's error schema

### Requirement: A usage problem carries no surface prefix
A usage error's problem SHALL NOT begin with a surface's name or prefix, such as `troupe:`. Each surface SHALL add
its own prefix when it renders the error, so the CLI prints `troupe: ` exactly once at the start of the problem.

#### Scenario: The prefix appears once
- **WHEN** a person runs `troupe perform tester --runner scripted`
- **THEN** the first line of standard error starts with `troupe: ` and does not contain `troupe: troupe:`
- **AND** the error's problem data does not start with `troupe:`

#### Scenario: Every usage shape is prefix-free
- **WHEN** the CLI reports any usage error, whether an unknown command, an unknown flag, a dash-leading value, a
  missing argument, a missing one-of, conflicting options, an extra argument, a missing value, an invalid value or
  the backstop
- **THEN** its problem does not start with `troupe:`

### Requirement: A usage error names the command it concerns and points at its help
A usage error found after the command line has chosen a command SHALL name that command (for example
`troupe perform`) in its problem and in its details, and its fix SHALL point at that command's help
(`troupe perform --help`) unless it gives a more specific fix. A usage error found before any command is chosen SHALL
point at `troupe --help`.

#### Scenario: A command's usage error points at the command's help
- **WHEN** a person runs `troupe logs` with no run
- **THEN** the problem names `troupe logs`
- **AND** the fix says to run `troupe logs --help`

#### Scenario: An error before any command points at the root help
- **WHEN** a person runs `troupe nosuchthing`
- **THEN** the fix points at `troupe --help`

### Requirement: Each usage shape has its own code
Each usage shape SHALL have its own code, exiting 2, with details naming the command and what was wrong:
`usage.missing-argument`, `usage.missing-one-of`, `usage.conflicting-options`, `usage.extra-argument`,
`usage.missing-value` and `usage.invalid-value`. The scenarios define each shape.

#### Scenario: A required option is missing
- **WHEN** a person runs `troupe perform tester --no-effect-check`
- **THEN** it fails with `usage.missing-argument`, naming `troupe perform` and `--runner`

#### Scenario: A required positional is missing
- **WHEN** a person runs `troupe logs`
- **THEN** it fails with `usage.missing-argument`, naming `troupe logs` and the run

#### Scenario: A required one-of group got none
- **WHEN** a person runs `troupe perform tester --runner scripted`
- **THEN** it fails with `usage.missing-one-of`, naming `troupe perform`, `--expect` and `--no-effect-check`

#### Scenario: Two exclusive options given
- **WHEN** a person runs `troupe perform tester --runner scripted --expect out.txt --no-effect-check`
- **THEN** it fails with `usage.conflicting-options`, naming `troupe perform`, `--expect` and `--no-effect-check`

#### Scenario: A repeatable option given twice is not a conflict
- **WHEN** a person gives `--expect a.txt --expect b.txt` and no `--no-effect-check`
- **THEN** no `usage.conflicting-options` error is reported

#### Scenario: Too many positional values
- **WHEN** a person runs `troupe status one two`
- **THEN** it fails with `usage.extra-argument`, naming `troupe status` and `two`

#### Scenario: An option with no value at the end
- **WHEN** a person runs `troupe status --limit`
- **THEN** it fails with `usage.missing-value`, naming `troupe status` and `--limit`

#### Scenario: An option followed by another flag instead of its value
- **WHEN** a person runs `troupe status --limit --json`
- **THEN** it fails with `usage.missing-value`, naming `--limit`

#### Scenario: A value of the wrong type
- **WHEN** a person runs `troupe status --limit notanumber`
- **THEN** it fails with `usage.invalid-value`, naming `troupe status`, `--limit` and `notanumber`

#### Scenario: Values after `--` count as positionals
- **WHEN** a person runs `troupe status -- -5 -6`
- **THEN** it fails with `usage.extra-argument`, naming `-6`

### Requirement: An unanticipated usage problem is still reported as structured data
A usage problem the CLI's own checks do not recognise SHALL be reported as `usage.invalid`, exiting 2, with the
underlying message as its problem (with no surface prefix), the command in its details (or none, before a command is
chosen), and a fix pointing at the relevant help. It SHALL NOT fall through to a success or to another code.

#### Scenario: A parse failure the checks did not anticipate
- **WHEN** the argument parser reports a failure that is not one of the named usage shapes
- **THEN** the error is `usage.invalid`, exits 2, and validates against the protocol's error schema

### Requirement: Exit codes are defined in one place
Every exit code the CLI can return SHALL be defined in a single named table that the CLI and its documentation both
use. The CLI SHALL NOT return a code that is absent from that table.

#### Scenario: Every returned code is documented
- **WHEN** the CLI exits for any reason covered by the test suite
- **THEN** the exit code appears in the exit-code table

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

### Requirement: Status and logs commands
`troupe status [<ref>] [--limit <n>]` SHALL show performances and runs, and `troupe logs <ref> [--follow]` SHALL show
a run's log, each as the `status` and `logs` queries return them, where `<ref>` names a run or a performance. Each
line of the list SHALL start with the performance's id. Both SHALL show the store's notices, and the notices the query
derives when it reads a run, on standard error. The notices a run recorded are part of its history, shown as its
summary and log are.

#### Scenario: Logs from another terminal
- **WHEN** a person runs `troupe logs <run> --follow` in another terminal while the run is going
- **THEN** each event appears as it is recorded, and the command exits 0 when the run's end is recorded

#### Scenario: A derived notice stays on standard error
- **WHEN** a person runs `troupe logs <run>` for an `interrupted` run that recorded a `run.silent` notice
- **THEN** the `run.silent` notice is on standard output, among the events, and `run.interrupted` is on standard
  error

### Requirement: Query results as JSON
`troupe status` and `troupe logs` SHALL take `--json`, which writes the query's result to standard output exactly in
its protocol shape. With `--follow`, each update SHALL be written as one line, then the result.

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json`
- **THEN** standard output is one JSON document that validates against the `status` result schema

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

### Requirement: Perform says where a worktree run works
`troupe perform` SHALL show, on standard error before the first event, the workspace of a worktree run with its
path. A rehearsal SHALL show the workspace it would use. At a worktree run's end, the CLI SHALL say what became of
its changes: kept at the gate, naming the files and who approved them; waiting at a gate, naming the role and how to
see, approve or reject them; or pending, naming how to see, accept or discard them.

#### Scenario: The end of a worktree run
- **WHEN** a worktree run ends `failed` with changes
- **THEN** standard error names the worktree and the commands `troupe diff`, `troupe accept` and `troupe discard` for
  the run

#### Scenario: The end of a run kept at the gate
- **WHEN** a worktree run ends `succeeded` and `troupe` keeps its changes to `src/a.txt`
- **THEN** standard error says its changes were kept, approved by `troupe`, naming `src/a.txt`

#### Scenario: The end of a run waiting at a gate
- **WHEN** a worktree run's gate raises a cue for `director` after `troupe` passed on a conflict in `src/a.txt`
- **THEN** standard error says the run waits for `director` because `src/a.txt` conflicts, names the worktree, and
  names `troupe diff`, `troupe approve` and `troupe reject` for the run

#### Scenario: Rehearsing a worktree perform
- **WHEN** a person runs `troupe perform tester --rehearse` for an actor whose workspace is `worktree`
- **THEN** it shows workspace `worktree` and the base commit it would use
- **AND** no worktree is made

### Requirement: Init makes a theatre in the current directory
`troupe init` SHALL make `.troupe/` in the working directory, holding a `.gitignore` and a `.gitattributes` with the
patterns troupe keeps in them, and nothing else. It SHALL record no event and define no actor, and SHALL print the
theatre it made and the files it wrote.

#### Scenario: Init in a fresh repository
- **WHEN** a person runs `troupe init` at the root of a git repository with no `.troupe/` in it or above it
- **THEN** `.troupe/.gitignore` holds `local/` and `.*.troupe~`, and `.troupe/.gitattributes` holds
  `events/** -text` and `actors/** -text`
- **AND** `.troupe/` holds nothing else, no event is recorded, and the exit code is 0

#### Scenario: Init in a subdirectory of a repository
- **WHEN** a person runs `troupe init` in `app/` of a git repository with no `.troupe/` in `app/` or above it
- **THEN** the theatre is `app/`, and `app/.troupe/` is made

#### Scenario: Commands find the new theatre
- **WHEN** a person runs `troupe init` and then `troupe status` in the same directory
- **THEN** `troupe status` succeeds, listing no runs, rather than failing with `theatre.not-found`

### Requirement: Init refuses where a theatre already exists
`troupe init` SHALL be refused with `theatre.exists` when the working directory or any directory above it holds
`.troupe`, naming the existing theatre's root and saying to use it. It SHALL change nothing.

#### Scenario: A theatre here
- **WHEN** a person runs `troupe init` in a directory that holds `.troupe/`
- **THEN** it fails with `theatre.exists`, naming that directory
- **AND** nothing in `.troupe/` changes

#### Scenario: A theatre above
- **WHEN** a person runs `troupe init` in `src/` of a project whose root holds `.troupe/`
- **THEN** it fails with `theatre.exists`, naming the project's root
- **AND** no `src/.troupe/` is made

#### Scenario: A file in the way
- **WHEN** a person runs `troupe init` in a directory that holds a file named `.troupe`
- **THEN** it fails with `theatre.exists`, naming the file and saying it isn't a directory
- **AND** the file is unchanged

### Requirement: Init refuses outside a repository
`troupe init` SHALL be refused with `vcs.not-a-repository` when the working directory isn't in a repository of the
theatre's version-control adapter, with a fix that says how to make one. With git, the fix SHALL name `git init`.
troupe SHALL NOT make the repository itself.

#### Scenario: No git repository
- **WHEN** a person runs `troupe init` in a directory that isn't in a git work tree
- **THEN** it fails with `vcs.not-a-repository`, naming the directory, and the fix names `git init`
- **AND** no `.troupe/` and no `.git` are made

#### Scenario: Inside a repository's git directory
- **WHEN** a person runs `troupe init` inside a repository's `.git/` directory
- **THEN** it fails with `vcs.not-a-repository`

### Requirement: Init prints the next steps for its audition
After an audition, `troupe init` SHALL print, in order: committing `.troupe/`, allowing the local stage when policy
doesn't already allow it, and `troupe perform review` with an example `--direction`. For Claude Code it SHALL say that
Claude Code must be installed and logged in. The allow step SHALL say to add its line to the shell profile once, naming
the profile for the platform, so that it applies to every theatre the person runs.

#### Scenario: Next steps when policy doesn't allow the local stage
- **WHEN** a person runs `troupe init --audition` with `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE` unset
- **THEN** standard output shows a `git add .troupe` and `git commit` step, then the step that sets
  `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE=true`, then `troupe perform review --direction "..."`

#### Scenario: Next steps when policy already allows it
- **WHEN** a person runs `troupe init --audition` with `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE=true`
- **THEN** standard output shows the commit step and the perform step, and no policy step

#### Scenario: The allow step says to set it once, in the shell profile
- **WHEN** a person on Linux or macOS runs `troupe init --audition` with `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE`
  unset
- **THEN** the allow step's note names `~/.zshrc` and `~/.bashrc`, says to add the line once, and that it then applies
  to every theatre
- **AND** it doesn't say to set it in each shell

#### Scenario: The allow step on Windows names the PowerShell profile
- **WHEN** a person on Windows runs `troupe init --audition` with `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE` unset
- **THEN** the allow step's line is the `$env:` form, and its note names the PowerShell profile (`$PROFILE`)

#### Scenario: The printed steps work in an empty repository
- **WHEN** a person runs `troupe init --audition --runner scripted` in an empty git repository, then each printed
  step in order, offline
- **THEN** the `troupe perform review` it printed runs `lead` then `reviewer`, both `succeeded`, waits at
  `reviewer`'s gate for `director`, and exits 4
- **AND** `troupe approve` on the performance then lands the flow's work in the theatre and exits 0

#### Scenario: The printed steps work with Claude Code
- **WHEN** a person with Claude Code installed and logged in runs `troupe init --audition` in an empty git
  repository, then each printed step in order
- **THEN** the `troupe perform review` it printed runs both steps, waits at `reviewer`'s gate for `director`, and
  exits 4

#### Scenario: The perform step names the gate
- **WHEN** a person runs `troupe init --audition`
- **THEN** the perform step's note says `lead` runs first and troupe passes its work on, that `reviewer` then waits
  for the person, names `troupe diff`, `troupe approve` and `troupe reject` but not `troupe accept`, and says
  `troupe perform lead` runs `lead` alone

#### Scenario: The note says what each gate does, from the result
- **WHEN** an `init` result's flow has one step, or an earlier step whose approvers start with a person's role
- **THEN** the note says that step's work waits for the person, and doesn't say troupe passes it on

### Requirement: Init's audition runner is named with --runner
`troupe init --audition --runner <runner>` SHALL define the example actor for that runner. Claude Code SHALL be the
runner when `--runner` is absent. A runner troupe doesn't know SHALL be refused with `runner.unknown`, naming the
runners troupe has, before anything is made. A runner troupe knows but isn't installed SHALL be refused with
`runner.not-installed`, naming its extra, before anything is made. `--runner` without `--audition` SHALL be refused as
a usage error.

#### Scenario: The scripted runner
- **WHEN** a person runs `troupe init --audition --runner scripted`
- **THEN** `.troupe/actors/lead.yaml` names the runner `scripted`

#### Scenario: The Ollama runner
- **WHEN** a person runs `troupe init --audition --runner ollama` with its extra installed
- **THEN** `.troupe/actors/lead.yaml` names the runner `ollama`

#### Scenario: The OpenAI runner
- **WHEN** a person runs `troupe init --audition --runner openai` with its extra installed
- **THEN** `.troupe/actors/lead.yaml` names the runner `openai`, and config's `actors.lead.runtime` is `openai`

#### Scenario: The Anthropic runner
- **WHEN** a person runs `troupe init --audition --runner anthropic` with its extra installed
- **THEN** `.troupe/actors/lead.yaml` names the runner `anthropic`, and config's `actors.lead.runtime` is `anthropic`

#### Scenario: A runner troupe doesn't know
- **WHEN** a person runs `troupe init --audition --runner gemini`
- **THEN** it fails with `runner.unknown`, naming `gemini`, `anthropic`, `claude-code`, `mistralrs`, `ollama`,
  `openai` and `scripted`
- **AND** no `.troupe/` is made

#### Scenario: The LM Studio runner
- **WHEN** a person runs `troupe init --audition --runner lm-studio`
- **THEN** it fails with `runner.unknown`, naming `lm-studio` and the runners troupe has
- **AND** no `.troupe/` is made

#### Scenario: A runner that isn't installed
- **WHEN** a person runs `troupe init --audition --runner example`, whose extra is `example`, without it installed
- **THEN** it fails with `runner.not-installed`, naming `example` and `troupe-run[example]`
- **AND** no `.troupe/` is made, and `--rehearse` refuses the same way

#### Scenario: The Anthropic runner when it isn't installed
- **WHEN** a person runs `troupe init --audition --runner anthropic` without its extra installed
- **THEN** it fails with `runner.not-installed`, naming `anthropic` and `troupe-run[anthropic]`
- **AND** no `.troupe/` is made

#### Scenario: The Ollama runner when it isn't installed
- **WHEN** a person runs `troupe init --audition --runner ollama` without its extra installed
- **THEN** it fails with `runner.not-installed`, naming `ollama` and `troupe-run[ollama]`
- **AND** no `.troupe/` is made

#### Scenario: The OpenAI runner when it isn't installed
- **WHEN** a person runs `troupe init --audition --runner openai` without its extra installed
- **THEN** it fails with `runner.not-installed`, naming `openai` and `troupe-run[openai]`
- **AND** no `.troupe/` is made

#### Scenario: A runner without an audition
- **WHEN** a person runs `troupe init --runner scripted`
- **THEN** it exits with the usage-error code, with `usage.missing-argument` naming `troupe init` and `--audition`
- **AND** no `.troupe/` is made

### Requirement: Init can be rehearsed
`troupe init --rehearse`, with or without an audition, SHALL run every check init runs, show the theatre it would
make, the files it would write and, for an audition, the change it would record. It SHALL make, write and record
nothing, and exit with the "would change" code, or with a refusal's own code.

#### Scenario: Rehearsing an audition
- **WHEN** a person runs `troupe init --audition --rehearse` in a fresh git repository
- **THEN** it shows `.troupe/`, its git files, the actor files, and the change's entries for `actors.lead`
- **AND** no `.troupe/` is made, and the exit code is the "would change" code

#### Scenario: Rehearsing where a theatre exists
- **WHEN** a person runs `troupe init --rehearse` in a directory that holds `.troupe/`
- **THEN** it exits with the code of `theatre.exists`

### Requirement: Status and logs show a run's audit
`troupe status <run>` SHALL show a run's audit beside its outcome: each change outside the declaration, with its
path, what happened to it and the effect it needed; that every change was declared, when none was outside; or that
the audit couldn't run, with its error. `troupe logs <run>` SHALL show the same after the run's outcome. A run with no
audit recorded SHALL show no audit line.

#### Scenario: Status of a timed-out run that changed a file outside its declaration
- **WHEN** a person runs `troupe status <run>` for a run that timed out after writing `notes.md`, which its actor
  doesn't declare
- **THEN** the output shows outcome `timed-out`, and that `notes.md` was added outside the declaration and needed
  `write`

#### Scenario: Logs of a cancelled run that changed a file outside its declaration
- **WHEN** a person runs `troupe logs <run>` for a cancelled run that removed `README.md`, which its actor doesn't
  declare deleting
- **THEN** after the events, the output shows the run's outcome `cancelled`, and that `README.md` was removed outside
  the declaration and needed `delete`

#### Scenario: Status of a failed run that stayed inside its declaration
- **WHEN** a person runs `troupe status <run>` for a failed run whose every change was declared
- **THEN** the output says every change the run made was declared

#### Scenario: Status of a run in the theatre that changed a file outside its declaration
- **WHEN** a person runs `troupe status <run>` for a failed run in the theatre whose audit names `notes.md`
- **THEN** the output also says a run in the theatre counts every change made there while it ran, by anyone

#### Scenario: Status of a run with no audit
- **WHEN** a person runs `troupe status <run>` for a run whose runner never started
- **THEN** the output has no audit line

### Requirement: Status and logs show a run's recorded notices
`troupe status <run>` SHALL list each notice the run recorded, with the time it was recorded, its code and its
problem. `troupe status` SHALL add a run's notice count to its line when it recorded any. `troupe logs <run>` SHALL
show each recorded notice on standard output, on its own line among the run's events in recorded order, marked as a
notice. A run that recorded no notice SHALL show no notice line.

#### Scenario: Status of a run that fell silent
- **WHEN** a person runs `troupe status <run>` for a run that recorded a `run.silent` notice
- **THEN** the output lists the notice with its time, the code `run.silent` and its problem

#### Scenario: The list of runs
- **WHEN** a person runs `troupe status` and one listed run recorded two notices
- **THEN** that run's line says it has 2 notices, and the other runs' lines say nothing about notices

#### Scenario: Logs of a run that retried
- **WHEN** a person runs `troupe logs <run>` for a run that sent `init`, a `retry` event and a result
- **THEN** standard output shows the `init` line, the `retry` line, a notice line for `run.retrying`, then the result
  line

#### Scenario: Following a run that falls silent
- **WHEN** a person runs `troupe logs <run> --follow` while the run falls silent
- **THEN** the `run.silent` notice line appears on standard output once it is recorded, among the event lines

#### Scenario: A run with no notices
- **WHEN** a person runs `troupe status <run>` for a run that recorded no notice
- **THEN** the output has no notice line

### Requirement: Status shows a run's tokens and cost
`troupe status <run>` SHALL show, after the run's event count, a `tokens:` line naming each token counter the run's
summary carries, and a `cost:` line with the amount and its kind: `reported by the service`, or, with `~` before the
amount, `estimated from the runtime's price`. A run whose summary has no `usage` SHALL show no `tokens:` line, and one
with no `cost` no `cost:` line.

#### Scenario: A run whose service reported its cost
- **WHEN** a person runs `troupe status <run>` for a run whose summary has `usage` of 1204 input, 9817 output, 182330
  cache-read and 14022 cache-write tokens, and `cost` 0.4213 `reported`
- **THEN** after `events:` the output shows
  `tokens: 1,204 input, 9,817 output, 182,330 cache read, 14,022 cache write` and
  `cost: $0.4213, reported by the service`

#### Scenario: A run whose cost was estimated
- **WHEN** a person runs `troupe status <run>` for a run whose summary has `usage` of 3410 input, 2066 output, 21504
  cache-read and 0 cache-write tokens, and `cost` 0.0136 `estimated`
- **THEN** the output shows `tokens: 3,410 input, 2,066 output, 21,504 cache read, 0 cache write` and
  `cost: ~$0.0136, estimated from the runtime's price`

#### Scenario: A run whose runner reported neither
- **WHEN** a person runs `troupe status <run>` for an Ollama run whose summary has no `usage` and no `cost`
- **THEN** the output has no `tokens:` line and no `cost:` line

#### Scenario: Tokens but no price
- **WHEN** a person runs `troupe status <run>` for an OpenAI run with no price, whose summary has `usage` and no `cost`
- **THEN** the output shows the `tokens:` line and no `cost:` line

#### Scenario: A counter the runner left out
- **WHEN** a person runs `troupe status <run>` for a run whose `usage` has no `cacheWriteTokens`
- **THEN** the `tokens:` line names input, output and cache read only, and never shows 0 cache write

### Requirement: The list of runs shows each run's cost
`troupe status` SHALL end a run's line with its cost when its summary carries one: the amount for a reported cost,
and `~` before the amount and `estimated` after it for an estimate. A run with no `cost` SHALL show none on its
line, and the list SHALL show no token counts.

#### Scenario: Runs with a reported cost, an estimate and neither
- **WHEN** a person runs `troupe status` and the listed runs are one with 42 events and a reported cost of 0.4213,
  one with 17 events and an estimated cost of 0.0136, and one with 17 events and no cost
- **THEN** the first line ends `42 events, $0.4213`, the second ends `17 events, ~$0.0136 estimated`, and the third
  ends `17 events`

#### Scenario: A run with notices and a cost
- **WHEN** a person runs `troupe status` and a listed run recorded 2 notices and reported a cost of 0.4213
- **THEN** its line ends `2 notices, $0.4213`

### Requirement: Logs show a run's tokens and cost on its result
Wherever troupe shows a run's `result` event as a line (`troupe logs`, with or without `--follow`, and `perform`'s
event lines), the line SHALL end with the tokens and cost the result carries, in brackets, an estimate marked with
`~` and `estimated` and a reported cost with `reported`. A result with neither SHALL show no brackets; one with only
one of them SHALL show only that one.

#### Scenario: A result with a reported cost
- **WHEN** a person runs `troupe logs <run>` for a run whose result is ok, with message `All 18 tests pass.`, the
  four counters 1204, 9817, 182330 and 14022, and `costUsd` 0.4213
- **THEN** the result line ends `result: ok: All 18 tests pass. (tokens 1,204 in, 9,817 out, 182,330 cache read,
  14,022 cache write; cost $0.4213, reported)`

#### Scenario: A result with an estimated cost
- **WHEN** a person runs `troupe logs <run>` for a run whose result is ok, with message `Reviewed 3 files.`, the
  counters 3410, 2066, 21504 and 0, and `estimatedCostUsd` 0.0136
- **THEN** the result line ends `result: ok: Reviewed 3 files. (tokens 3,410 in, 2,066 out, 21,504 cache read,
  0 cache write; cost ~$0.0136, estimated)`

#### Scenario: A result with neither
- **WHEN** a person runs `troupe logs <run>` for a run whose result carried no usage and no cost
- **THEN** the result line ends with the result's message, with nothing after it

#### Scenario: A result with tokens and no cost
- **WHEN** a person runs `troupe logs <run>` for a run whose result carried usage and no cost
- **THEN** the result line ends with the tokens in brackets and no cost

#### Scenario: The footer doesn't repeat them
- **WHEN** a person runs `troupe logs <run>` for a run whose result carried usage and a cost
- **THEN** the `run <id>: <outcome>` line after the events shows neither

### Requirement: A cost is shown to four decimal places, never as a false zero
troupe SHALL show a cost in US dollars to four decimal places. A non-zero cost that would show as `$0.0000` SHALL be
shown as `under $0.0001`, and an estimate as `~under $0.0001`. A cost reported or estimated as exactly 0 SHALL be
shown as `$0`. Token counts SHALL be shown with a comma between each group of three digits.

#### Scenario: A tiny estimate
- **WHEN** a person runs `troupe status <run>` for a run whose `cost` is 0.00003 `estimated`
- **THEN** the output shows `cost: ~under $0.0001, estimated from the runtime's price`

#### Scenario: A cost of exactly zero
- **WHEN** a person runs `troupe status <run>` for a run whose `cost` is 0 `reported`
- **THEN** the output shows `cost: $0, reported by the service`

#### Scenario: Rounding
- **WHEN** a person runs `troupe status <run>` for a run whose `cost` is 0.123456 `reported`
- **THEN** the output shows `cost: $0.1235, reported by the service`

### Requirement: An audition on a runner in an extra names the extra
After an audition whose runner is installed through an extra of `troupe-run`, the perform step's notes SHALL say that
the runner comes with `troupe-run[<extra>]`, so whoever runs the theatre elsewhere installs it. An audition on a runner
in the base install SHALL NOT mention an extra.

#### Scenario: A library-backed runner
- **WHEN** a person with `troupe-run[example]` installed runs `troupe init --audition --runner example`
- **THEN** the perform step's notes name `troupe-run[example]` and the install page

#### Scenario: A base runner
- **WHEN** a person runs `troupe init --audition --runner scripted`
- **THEN** no step's notes mention an extra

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

### Requirement: Init with an audition warms its runner's engine
After `troupe init --audition` records the audition, when the runner troupe knows has a warm-up, init SHALL say it
has started, run it once, bounded by a named limit, and report how it went as a notice: warmed up, failed with the
runner's problem and fix, or cut off at the limit. A rehearsal SHALL NOT run it.

#### Scenario: A runner whose engine warms up
- **WHEN** a person runs `troupe init --audition --runner mistralrs` on macOS
- **THEN** init first sends `runner.warming-up`, and its notices include `runner.warmed-up`, naming the runner and how
  long it took

#### Scenario: A runner that can't run here
- **WHEN** the runner's warm-up reports the `mistralrs.unsupported-python` error
- **THEN** init succeeds, and its notices include `runner.warm-up-failed` with the runner's problem and fix

#### Scenario: A warm-up past its limit
- **WHEN** the warm-up takes longer than `RUNNER_WARM_UP_TIMEOUT_SECONDS`
- **THEN** it's stopped, and the notice `runner.warm-up-cut-off` says the first run finishes it

#### Scenario: A rehearsal
- **WHEN** a person runs `troupe init --audition --runner mistralrs --rehearse`
- **THEN** no warm-up runs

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

### Requirement: An audition defines working example actors and a flow
`troupe init --audition` SHALL make the theatre as `troupe init` does, and SHALL define the example actors `lead` and
`reviewer` and the flow `review` in the same command. On success it SHALL print the actors, their runner, the flow's
steps, the files written, and the next steps. When the actors have characters, it SHALL say to change them by editing
`.troupe/actors/lead.md` and `.troupe/actors/reviewer.md`.

#### Scenario: An audition with the default runner
- **WHEN** a person runs `troupe init --audition` in a fresh git repository
- **THEN** `lead`'s and `reviewer`'s files in `.troupe/actors/` name the runner `claude-code` and hold their
  characters, and `.troupe/flows/review.yaml` holds the flow
- **AND** standard output names `lead`, `reviewer`, `claude-code`, the flow `review` as `lead`, then `reviewer`, and
  every file

#### Scenario: Config shows the actor
- **WHEN** a person runs `troupe init --audition` and then `troupe config get actors.lead.runner`
- **THEN** it prints `claude-code`

#### Scenario: The character is changed by editing its file
- **WHEN** a person runs `troupe init --audition`, writes text of their own into the `.troupe/actors/lead.md` it
  names, then runs `troupe perform lead --rehearse`
- **THEN** the rehearsal isn't refused, and `troupe config get actors.lead.character` prints the file's text

#### Scenario: The flow can be rehearsed once the theatre is committed
- **WHEN** a person runs `troupe init --audition --runner scripted`, commits `.troupe`, then
  `troupe perform review --rehearse`
- **THEN** the rehearsal shows both steps, `reviewer`'s approvers `director` from the step, and records nothing

### Requirement: Status and logs show an actor's current name
When a run's actor has been renamed since the run, `troupe status` and `troupe logs` SHALL show the name it ran under
followed by its current name, as `tester (now qa)`, following a chain of renames to the current name: status in the
run's actor column or line, and logs in an `actor:` line after the run's outcome. A run's recorded actor SHALL NOT
change.

#### Scenario: A run before a rename
- **WHEN** a run of `tester` is recorded, then `tester` is renamed `qa`, and a person runs `troupe status`
- **THEN** the run's line shows `tester (now qa)`

#### Scenario: A chain of renames
- **WHEN** a run of `tester` is recorded, then `tester` is renamed `qa` and `qa` renamed `checker`, and a person runs
  `troupe logs` on the run
- **THEN** it shows `actor: tester (now checker)`

#### Scenario: An actor that wasn't renamed
- **WHEN** a run's actor has its name still
- **THEN** status shows the name alone, and logs adds no `actor:` line

#### Scenario: An actor removed since
- **WHEN** a run's actor has been removed since, with no rename
- **THEN** status shows the name alone, and logs adds no `actor:` line

### Requirement: Perform names the new name of a renamed actor
`troupe perform` on a name config no longer holds because it was renamed SHALL be refused as for any unknown actor,
and its fix SHALL name the actor's current name.

#### Scenario: Performing the old name
- **WHEN** `tester` has been renamed `qa`, and a person runs `troupe perform tester`
- **THEN** it is refused as an unknown actor, and the fix says `tester` was renamed `qa`

### Requirement: Perform says a waiting run succeeded and why it exits 4
When `troupe perform`'s run succeeds and its work waits at its gate, its message on standard error SHALL say the run
succeeded, name the role its work waits for, and say that exit 4 means waiting for that role, not failure. It SHALL
still name the worktree and `troupe diff`, `troupe approve` and `troupe reject` for the run.

#### Scenario: A first run waits for director
- **WHEN** a worktree run of an actor with approvers `[director]` ends `succeeded` with changes
- **THEN** standard error says the run succeeded and its work waits at its gate for `director`
- **AND** it says exit 4 means waiting for `director`, not failure, and names the worktree and `troupe diff`,
  `troupe approve` and `troupe reject` for the run
- **AND** `troupe perform` exits 4

#### Scenario: A waiting run after a conflict
- **WHEN** a worktree run's gate raises a cue for `director` after `troupe` passed on a conflict in `src/a.txt`
- **THEN** standard error says the run succeeded, that its work waits for `director` because `src/a.txt` conflicts,
  and that exit 4 means waiting, not failure
