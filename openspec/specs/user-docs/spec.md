# user-docs Specification

## Purpose

Capability: `cap:user-docs`

troupe's user documentation, which troupe.run's `/docs` is built from: where it lives, the page contract the site
builds from, which reference is generated and how it's kept true, how pages describe built and unbuilt behaviour,
and the vocabulary rules they follow.

## Requirements

### Requirement: The user docs live in docs/, laid out as the site's sections
troupe's user documentation SHALL live under `docs/`, as Markdown pages in the site's `/docs` sections: `programme/`,
`opening-night/`, `the-company/`, `stagecraft/`, `prompt-book/` and `backstage/`. A page's path under `docs/` SHALL be
its path under troupe.run's `/docs`. Documentation for people working on troupe itself SHALL live under
`contributing/`, never under `docs/`.

#### Scenario: A page and its published path
- **WHEN** the site builds `docs/the-company/theatres.md`
- **THEN** it publishes it at `/docs/the-company/theatres/`

#### Scenario: A contributor doc
- **WHEN** someone documents how the event store lays out its files
- **THEN** the page goes under `contributing/`, and nothing under `docs/` links to it by a relative path

#### Scenario: The pages the site has today
- **WHEN** the user docs are listed
- **THEN** they hold every page the website's `/docs` holds today, except `programme/status-and-roadmap.md` and
  `backstage/contributing.md`, which stay with the website

### Requirement: Every page carries the site's front matter
Every page under `docs/` SHALL start with front matter holding a `title` and a `description`, both non-empty strings,
and a `status` of `written` or `planned`. A `planned` page SHALL have a non-empty `purpose` and no body. A `written`
page SHALL have a body and SHALL set `prerelease` to `true` or `false` explicitly, never relying on the site's
default. Any other key, or a value of the wrong type, SHALL fail the docs check, naming the page, the key and what is
allowed.

#### Scenario: A page with a missing description
- **WHEN** a page's front matter has a `title` and no `description`
- **THEN** the docs check fails, naming the page and `description`

#### Scenario: An unknown key
- **WHEN** a page's front matter has `staus: written`
- **THEN** the docs check fails, naming the page, `staus` and the keys that are allowed

#### Scenario: A planned page with text
- **WHEN** a page with `status: planned` has a body
- **THEN** the docs check fails, naming the page, and says to set `status: written` or remove the body

#### Scenario: A written page that leaves prerelease out
- **WHEN** a page with `status: written` has no `prerelease` key
- **THEN** the docs check fails, naming the page, and says to set `prerelease: true` if the page describes behaviour
  troupe doesn't have yet, and `false` otherwise

### Requirement: A page's prerelease flag says whether it describes unbuilt behaviour
A page that describes any behaviour troupe doesn't have yet SHALL set `prerelease: true`. A page that describes only
what troupe does today SHALL set `prerelease: false`. The glossary defines words rather than behaviour, and SHALL set
`prerelease: false`.

#### Scenario: The glossary
- **WHEN** the glossary defines approval and landing check before a release has them
- **THEN** it still sets `prerelease: false`

### Requirement: Pages about unbuilt behaviour invent nothing
A page SHALL describe unbuilt behaviour only as far as a decided issue or an accepted spec settles it. Where
something it covers is still undecided, the page SHALL say so and link the open issue that will decide it, opening
one when none exists, and SHALL NOT describe a design for it.

#### Scenario: A page about the house
- **WHEN** a reader opens the house's page before the house is built
- **THEN** the page says that the house isn't built yet
- **AND** the page describes what #73 and #14 decided about the house, and links the open issue for what they leave
  open

#### Scenario: A page about runs
- **WHEN** a reader opens the performances and runs page
- **THEN** what it says about `troupe perform`, `status` and `logs` is what the CLI does today
- **AND** it says that `troupe perform` runs one actor today, not a performance of the whole process

#### Scenario: A page about something nobody has decided
- **WHEN** a reader opens the flows page while no issue decides how flows work
- **THEN** the page gives only the decided definition, says the rest isn't decided yet, and links the issue that
  will decide it

### Requirement: Generated reference is regenerated, never hand-edited
A page with a generated region SHALL mark the region's start and end, and name its source. The docs check SHALL fail
when a generated region differs from what its source produces now, naming the page, the region and the command that
regenerates it.

#### Scenario: A new CLI option
- **WHEN** a change adds an option to `troupe status` and doesn't regenerate the CLI page
- **THEN** the docs check fails, naming `docs/prompt-book/cli.md`, the CLI region, and the command to run

#### Scenario: An edit inside a generated region
- **WHEN** someone edits a field's description inside the events region by hand
- **THEN** the docs check fails until the region is regenerated, and the fix says to change the schema instead

#### Scenario: No config schema yet
- **WHEN** `protocol/schemas/` has no config schema
- **THEN** the config schema page's generated region says there is no config schema yet, and the check passes
- **AND** once a config schema is added, the check fails until the region is regenerated from it

### Requirement: The reference pages generate what has a source
The user docs SHALL generate these regions: the CLI's commands, arguments, options and help text from the CLI's own
definitions; the exit codes from the exit-code enum; every event troupe records, with its fields and their
descriptions, from `protocol/schemas/events/`; the config schema from `protocol/schemas/`; the value types from
`protocol/schemas/value.schema.json`; and every error and notice code from troupe's catalogue of codes and the
protocol's error and notice schemas.

#### Scenario: The events page
- **WHEN** a reader opens the events page
- **THEN** it lists every event schema under `protocol/schemas/events/`, each with every field its schema defines

#### Scenario: The value-types page
- **WHEN** a reader opens `docs/prompt-book/value-types.md`
- **THEN** it lists each of the nine types the value schema's declaration allows, each with every field its
  declaration takes and that field's description, and the value troupe records for it
- **AND** it says that a declaration with a field its type doesn't take, or a bound that isn't a value of its type,
  is refused

#### Scenario: The error codes page
- **WHEN** a reader opens `docs/prompt-book/error-codes.md`
- **THEN** it lists every error code troupe's catalogue declares, by family, each with its exit code, its meaning
  and the fields its details hold, and links each family's schema

#### Scenario: The notice codes page
- **WHEN** a reader opens `docs/prompt-book/notice-codes.md`
- **THEN** it lists every notice code troupe's catalogue declares, each with its meaning and the fields its details
  hold

#### Scenario: A code added without a meaning
- **WHEN** a change declares a new error code with an empty meaning
- **THEN** the docs check fails, naming the code and where its meaning goes

### Requirement: The CLI page's examples run as written
Each console example in the CLI reference that starts `$ troupe` SHALL be run, and its documented output SHALL match
what troupe prints.

#### Scenario: A changed error message
- **WHEN** a change rewords the unknown-command error and the CLI page still shows the old text
- **THEN** the docs check fails, naming the example

### Requirement: The changelog page shows the release-please changelogs
The changelog page SHALL show every part that `release-please-config.json` writes a changelog for, by linking its
changelog or naming the part, and SHALL NOT copy their entries. The docs check SHALL fail when the page links a
changelog that `release-please-config.json` doesn't write, or shows a part neither way.

#### Scenario: A release PR
- **WHEN** a release pull request updates `packages/troupe/CHANGELOG.md`
- **THEN** the changelog page needs no edit, and the docs check passes

#### Scenario: A misnamed changelog
- **WHEN** the changelog page names `packages/troupe/CHANGES.md`
- **THEN** the docs check fails, naming the page, the path and the changelogs release-please writes

#### Scenario: A part left off the page
- **WHEN** `release-please-config.json` writes a changelog for `troupe-runner-ollama`, and the changelog page neither
  links that changelog nor names the part
- **THEN** the docs check fails, naming the page and the part, and saying to link its changelog or, before its first
  release, name it

### Requirement: The changelog page links only changelogs that exist
The changelog page SHALL link a part's changelog only once the file exists in the repository. Until a part's first
release, the page SHALL name it, without a link, as a list item that starts with its component name in code. The
docs check SHALL fail when the page links a changelog that doesn't exist. It SHALL pass when the page names a part
whose changelog exists, so a first release pull request isn't blocked.

#### Scenario: A link to a changelog not written yet
- **WHEN** `plugins/runner-ollama/CHANGELOG.md` doesn't exist, and the changelog page links it
- **THEN** the docs check fails, naming the page and the path, and saying to name `troupe-runner-ollama` without a
  link until its first release

#### Scenario: A part not released yet
- **WHEN** `plugins/runner-ollama/CHANGELOG.md` doesn't exist, and the changelog page has the list item
  `` - `troupe-runner-ollama` ``
- **THEN** the docs check passes

#### Scenario: A first release
- **WHEN** a release pull request writes `plugins/runner-ollama/CHANGELOG.md` for the part's first release, and the
  changelog page still names `troupe-runner-ollama` without a link
- **THEN** the docs check passes, and the page links the changelog in a later pull request, once the release has
  merged

### Requirement: Links between pages resolve
Every relative link in a page under `docs/` SHALL resolve to a page under `docs/`, and every `#anchor` it names SHALL
be a heading in that page. A link from `docs/` to the rest of the repository SHALL be an absolute GitHub URL, since
the site publishes only `docs/`.

#### Scenario: A link to a moved page
- **WHEN** a page links `../the-company/theater.md`, which doesn't exist
- **THEN** the docs check fails, naming the page, the link and the line

#### Scenario: A link to a missing heading
- **WHEN** a page links `cli.md#global-options` and the CLI page has no such heading
- **THEN** the docs check fails, naming the page, the link and the anchors the target has

#### Scenario: A relative link out of the user docs
- **WHEN** a page under `docs/` links `../../protocol/README.md`
- **THEN** the docs check fails, and says to use the file's GitHub URL

### Requirement: The glossary is the single source of troupe's vocabulary
`docs/prompt-book/glossary.md` SHALL hold one table row per term, each term in plain text. It SHALL have rows for
stage, rehearsal, audition, system, cue, waiting, tool, approval, approver, landing check, question and escalation.
Cue's meaning SHALL say it's what lets a waiting performance carry on. No row but gate's SHALL use gate as a current
term. The glossary and the house's page SHALL NOT call the house's name unconfirmed ("TBC", "isn't final").

#### Scenario: A term in code font
- **WHEN** a glossary row's term is written `` `system` ``
- **THEN** the docs check fails, naming the row, and says to write the term plainly and name any literal in its
  meaning

#### Scenario: A missing term
- **WHEN** the glossary has no row for rehearsal
- **THEN** the docs check fails, naming rehearsal

#### Scenario: No question row
- **WHEN** the glossary has no row for question
- **THEN** the docs check fails, naming question

#### Scenario: No audition row
- **WHEN** the glossary has no row for audition
- **THEN** the docs check fails, naming audition

#### Scenario: A duplicate term
- **WHEN** the glossary has two rows for audition, at different places in the table
- **THEN** the docs check fails once, naming audition and that it has 2 rows, and says to keep one

#### Scenario: A duplicate that differs only in case or spacing
- **WHEN** the glossary has a row for "the house" and another for "The  House"
- **THEN** the docs check fails, naming the term as the first row writes it, and that it has 2 rows

#### Scenario: No approver row
- **WHEN** the glossary has no row for approver
- **THEN** the docs check fails, naming approver

#### Scenario: No waiting row
- **WHEN** the glossary has no row for waiting
- **THEN** the docs check fails, naming waiting

#### Scenario: No approval or landing check row
- **WHEN** the glossary has no row for approval, or none for landing check
- **THEN** the docs check fails, naming the missing term

#### Scenario: The gate row points on
- **WHEN** a reader looks up gate in the glossary
- **THEN** its row says gates went in 0.8.0 and links approval and landing check

#### Scenario: What the new rows say
- **WHEN** a reader reads the rows for approval, approver, landing check, cue and waiting
- **THEN** approval is a flow's step whose exits are its outcomes, approver is whoever chooses such a step's exit,
  landing check is troupe applying the whole diff when a flow lands, all or nothing, recording whether it was clean,
  cue names its kinds (a time, a question, an event and a landing conflict), and waiting names no gate

### Requirement: The user docs say theatre for a theatre
Every line in `docs/` that says "project", "repo" or "repository" (or their plurals) SHALL be recorded, with the
reason it isn't a theatre: for example, explaining what a theatre is, troupe itself, or a git repository as git
means it. Every other use SHALL fail the docs check. A recorded use that's no longer in the docs SHALL fail it too.

#### Scenario: A new "project"
- **WHEN** a page says "run troupe in your project"
- **THEN** the docs check fails, naming the page and line, and says to say "theatre" or record the use with its reason

#### Scenario: "repo" for a theatre
- **WHEN** a page says "set up troupe in an existing repo"
- **THEN** the docs check fails, naming the page and line, and says to say "theatre" or "project directory"

#### Scenario: A recorded use that was edited away
- **WHEN** the line a recorded use matches no longer says "project"
- **THEN** the docs check fails, naming the recorded use as stale

### Requirement: The first run leads with Claude Code and your own direction
The first-run walkthrough SHALL start from `troupe init --audition` in the reader's own repository, have them write
the `lead` actor's character into its file, and run `troupe perform review` with a `--direction` they type. Each
command it gives SHALL run as written in the docs check, with a stand-in `claude`.

#### Scenario: The Claude Code walkthrough runs as written
- **WHEN** the docs check runs each command the walkthrough gives, in order, in a git repository with a commit, with a
  stand-in `claude` on the path
- **THEN** `troupe init --audition` exits 0, and the `troupe perform review --direction "..."` it gives runs `lead`
  and then `reviewer` with no wait between them, and exits 4, waiting at `approve` for `director`
- **AND** the `troupe status`, `troupe logs --follow` and `troupe diff` it gives each exit 0 for that performance, and
  the `troupe answer <performance> keep` it gives exits 0 and lands the flow's work in the theatre

#### Scenario: The walkthrough's steps are the ones init prints
- **WHEN** the docs check compares the walkthrough's commit and allow commands with what `troupe init --audition`
  prints
- **THEN** they are the same commands

#### Scenario: The walkthrough keeps "you see it before it's yours"
- **WHEN** a reader reads the walkthrough's opening and its perform section
- **THEN** they say the flow waits for you once, at its `approve` step, before anything reaches your files, and that
  your files haven't changed while it waits

### Requirement: The first run has an offline path with the scripted runner
The first-run walkthrough SHALL give a way to try troupe with no account and no network: `troupe init --audition
--runner scripted` in a new repository, then the same steps. Each command it gives SHALL run as written in the docs
check, with no `claude` on the path.

#### Scenario: The offline walkthrough runs as written
- **WHEN** the docs check runs each command of the offline path, in order, in a new git repository with no `claude`
  on the path
- **THEN** its `troupe perform review` runs both steps and exits 4, waiting at `approve` for `director`
- **AND** its one `troupe answer <performance> keep` lands the file both steps wrote, with `reviewer`'s content, and
  exits 0

### Requirement: The first run explains the notice for uncommitted changes
The first-run walkthrough SHALL say that a run works from the latest commit, and show the `workspace.uncommitted-unseen`
notice `troupe perform` sends when the theatre has changes the run won't see, with its fix. The page's copy of the
notice SHALL be the text `troupe perform` sends.

#### Scenario: The page's notice is the one perform sends
- **WHEN** the docs check runs the walkthrough's `troupe perform` with a file changed since the last commit
- **THEN** standard error holds the notice as the page shows it, with the page's example count and commit read as the
  run's own

### Requirement: The first run gives the local-stage permission once
The first-run walkthrough SHALL say to add the line that allows the local stage to the reader's shell profile once,
naming `~/.zshrc`, `~/.bashrc` and the PowerShell profile, and that it then applies to every theatre they run. It
SHALL give the line for sh and for PowerShell, and SHALL NOT add a place troupe reads policy from.

#### Scenario: The allow line is the one policy reads
- **WHEN** the docs check runs the walkthrough's `troupe perform` without the allow line's variable, then with the
  value the page's line sets
- **THEN** the first is refused naming `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE=true`, and the second succeeds

#### Scenario: The page names the shell profiles
- **WHEN** the docs check reads the walkthrough's section on allowing the local stage
- **THEN** it names `~/.zshrc`, `~/.bashrc` and the PowerShell profile, and both the `export` and the `$env:` forms

### Requirement: No page offers a runner troupe doesn't have
Every runner a page under `docs/` names in a command or config line, as `--runner <name>` or `runner=<name>`, SHALL be
one troupe has. The docs check SHALL fail otherwise, naming the page, the line and the runners troupe has.

#### Scenario: A removed runner
- **WHEN** a page still says `troupe init --audition --runner lm-studio`
- **THEN** the docs check fails, naming the page, the line, `lm-studio` and the runners troupe has

#### Scenario: An engine reached through another runner
- **WHEN** a page defines a runtime for LM Studio and points an actor on the `anthropic` runner at it
- **THEN** the docs check passes

### Requirement: The first run says exit 4 is waiting, not failure
The first-run walkthrough SHALL say plainly that when `troupe perform` exits 4, the performance's steps so far
succeeded and it waits for you, and that 4 isn't a failure. It SHALL agree with the CLI reference's exit-code table,
which names 4 as `WAITING`.

#### Scenario: A reader sees exit 4
- **WHEN** a reader reaches the part of the first-run walkthrough where `troupe perform review` ends
- **THEN** it says both steps succeeded, that exit 4 means the flow waits for your answer at `approve`, and that it
  isn't a failure
- **AND** the CLI reference's exit-code table gives 4 as `WAITING`: a performance waiting for an answer, a time, an
  event or a landing conflict to be settled

### Requirement: The first run follows the flow and reads its lineage
The first-run walkthrough SHALL say the flow's steps and their exits, show where a performance is with `troupe status`
and `troupe logs <performance> --follow`, and read its lineage with `troupe status <performance>` and
`troupe logs <performance>`: who started each run, the exit each step took, and the landing's approvals, the
person's `keep` at `approve` and troupe's landing check. It SHALL no longer say flows aren't built.

#### Scenario: Reading back an approved flow
- **WHEN** the docs check runs the walkthrough's lineage commands after its `troupe answer <performance> keep`
- **THEN** each exits 0, `troupe status <performance>` shows the performance `completed` with its three steps, and
  `troupe logs <performance>` shows `lead` and `reviewer` exiting `done`, `approve` exiting `keep` answered as
  `director`, and troupe's landing check `clean`

#### Scenario: No page says flows aren't built
- **WHEN** a reader reads the first-run walkthrough's opening
- **THEN** it says a first performance runs a flow, and doesn't say flows come later

### Requirement: The glossary says what a question and an escalation are
The glossary's question meaning SHALL say it's a cue addressed to a role, carrying a brief. Its escalation meaning
SHALL say it's an agent asking a question mid-step, SHALL NOT say troupe defines research steps, and SHALL NOT say
escalation isn't built.

#### Scenario: Escalation as research steps
- **WHEN** the glossary's escalation row says troupe defines research steps
- **THEN** the docs check fails, naming escalation

#### Scenario: Escalation called unbuilt
- **WHEN** the glossary's escalation row says "Not built yet"
- **THEN** the docs check fails, naming escalation and saying an agent asks mid-step with `ask`

### Requirement: A stagecraft page walks one flow through every cue
The user docs SHALL have a stagecraft page that builds one flow in a new git repository, on the scripted runner, and
performs it to the end. The flow SHALL raise every kind of cue: a `wait` step whose input names an earlier actor's
declared output, an `ask` step, a `wait-for` step on a pull request, an agent waiting mid-step, and a landing
conflict, raised by changing a file in the theatre that the flow's work also changes. It SHALL name no gate,
approvers, `troupe approve` or `troupe reject`.

#### Scenario: The commands the page shows
- **WHEN** a reader follows the page
- **THEN** it shows `troupe status` while the flow waits, `troupe resume --now --reason`, `troupe question`, a wrong
  answer refused with its fix, `troupe answer`, `troupe diff` while the flow is paused, a `troupe resume` refused
  while the pull request is open, `troupe status` naming the file a landing conflicts in, `troupe accept` once that
  file is restored, and `troupe discard` ending a second performance

#### Scenario: What a real wait-for needs
- **WHEN** a reader reads the page's `wait-for` section
- **THEN** it says a real run needs a pull request in a repository on GitHub, and a token from `gh auth login` or
  `GITHUB_TOKEN`

#### Scenario: The page runs as written
- **WHEN** the docs check runs each command the page gives, in order, in a new git repository with no `claude` on the
  path, with the `github` source pointed at a stand-in for GitHub through `TROUPE_SOURCE_GITHUB_ENDPOINT`
- **THEN** the page's commands are exactly the ones the check runs, each exits with the code the page says, and the
  accept lands both actors' work in the theatre
- **AND** this holds on Linux, macOS and Windows

#### Scenario: What the page shows is what troupe prints
- **WHEN** the page shows a command's output
- **THEN** the lines shown are lines that command printed in the docs check, in the order it printed them, with only
  run ids and clock times standing for the reader's own, and each performance's id standing for its own

#### Scenario: A wrong answer is refused with its fix
- **WHEN** the docs check runs the page's `troupe answer` with a value that isn't one of the question's options
- **THEN** it exits 1, the refusal the page shows names the valid answers and the fix, and the question still waits
  for its answer

#### Scenario: Resume is refused while the pull request is open
- **WHEN** the docs check runs the page's first `troupe resume` at the `wait-for`, with the stand-in answering that
  the pull request is open
- **THEN** it exits 1 with the refusal the page shows, and the flow carries on only at the next resume, once the
  stand-in answers that it has merged

#### Scenario: The landing conflict
- **WHEN** the docs check runs the page's flow to its landing after the page's edit to a file the flow's work changes
- **THEN** perform exits 4, `troupe status` names that file and the fix `troupe accept` or `troupe discard`, and once
  the page restores the file, its `troupe accept` exits 0 with the work in the theatre

### Requirement: The glossary links the every-cue page
The glossary's meanings for cue, question and waiting SHALL each link to the page that walks one flow through every
cue.

#### Scenario: The glossary's cue row
- **WHEN** a reader reads the glossary's meaning for cue
- **THEN** it links to the every-cue page

### Requirement: The config reference expands every nested object
The generated config reference SHALL give every object a config field holds that has fields of its own, a field
table of its own: each such object once, however many fields hold it, and each field that holds it SHALL link to its
table. An object whose fields are names a person chooses SHALL say what each name's value holds.

#### Scenario: An actor's outputs
- **WHEN** a reader opens the config schema page's actor table
- **THEN** its `outputs` field links to a table for Outputs, which says each name's value is an output
  declaration and links to the value-types page

#### Scenario: A flow's steps
- **WHEN** a reader opens the config schema page's flow table
- **THEN** each step kind a flow's `steps` takes has a field table of its own

#### Scenario: An object two files share
- **WHEN** the actor's `runs` and the theatre's `runs` both hold Run limits, defined once
- **THEN** the page has one table for Run limits, and both fields link to it

#### Scenario: Two objects with the same title
- **WHEN** the actor and the theatre each define their own Questions, which differ
- **THEN** the page has a table for each, headed by the file that holds it, such as "Actor's questions" and
  "Theatre's questions", and each field links to its own

### Requirement: Generated pages link where users write values and read codes
The pages where a user declares a typed value SHALL link the value-types page: build-a-flow's sections on inputs,
an actor's outputs and asking a question, and roles-and-actors where it says what an actor's outputs are. The CLI
page's section on errors SHALL link the error and notice code pages.

#### Scenario: Declaring a flow input
- **WHEN** a reader of build-a-flow's inputs section wants the fields a number input takes
- **THEN** the section links `value-types.md`, where the number type's fields are listed

### Requirement: The build-a-flow page generates every tool
The build-a-flow page SHALL generate, from the tools' own declarations, every tool troupe has, with each of its
inputs and outputs and their descriptions.

#### Scenario: The tools' outputs
- **WHEN** a reader looks up what a `wait-until` step hands on
- **THEN** the build-a-flow page's tools region lists `until`, `due`, `resumed` and `early`, each with its description

#### Scenario: A new tool output
- **WHEN** a change adds an output to a tool's declaration and doesn't regenerate the build-a-flow page
- **THEN** the docs check fails, naming `docs/stagecraft/build-a-flow.md`, the tools region, and the command to run

### Requirement: The runs page generates what each runner gets
The performances and runs page SHALL generate, from troupe's runner table, every runner troupe knows with the
variables it gets from the environment of whoever performs.

#### Scenario: What each runner gets
- **WHEN** a reader looks up which of their variables the Ollama runner gets
- **THEN** the performances and runs page's runner-environment region has a row for `ollama` saying it gets none, and
  a row for every other runner troupe knows

#### Scenario: A runner gets a new variable
- **WHEN** a change adds a variable to a runner's entry in troupe's runner table and doesn't regenerate the page
- **THEN** the docs check fails, naming `docs/the-company/performances-and-runs.md`, the runner-environment region, and
  the command to run

### Requirement: No page promises research steps troupe doesn't define
No page under `docs/` SHALL say that troupe runs, or that a theatre defines, research steps before an agent asks. A
page MAY say that troupe defines none, and that an agent's instructions can tell it to research. The docs check SHALL
fail otherwise, naming the page and the line.

#### Scenario: The principles page
- **WHEN** `programme/principles.md` says an agent "runs the research steps your theatre defines"
- **THEN** the docs check fails, naming the page and the line

#### Scenario: The escalation page
- **WHEN** `the-company/escalation.md` says "troupe defines no research steps"
- **THEN** the docs check passes

### Requirement: Generated reference cites no internal design decisions
A description that a generated region is built from SHALL NOT cite a change's design decision, such as
"(wait-for design D5)", which a reader of the docs can't follow. The generator SHALL refuse such a description,
naming the schema, the field and the reference, and saying to drop it from the description.

#### Scenario: A design reference in an event's description
- **WHEN** an event schema's field description ends "(runner-resume design D10)"
- **THEN** regenerating the events page is refused, naming the schema file, the field and "runner-resume design D10"

### Requirement: A released part's changelog is linked
The changelog page SHALL link the changelog of every part that has a release tag (`<component>-v<version>`) in the
repository, rather than only naming it. The docs check SHALL fail otherwise, naming the part and its tag, and saying
to link its changelog. A repository with no release tags at all SHALL fail the check, never pass it unchecked.

#### Scenario: A released runner named without a link
- **WHEN** the tag `troupe-runner-ollama-v0.1.0` exists and the changelog page has the list item
  `` - `troupe-runner-ollama` ``
- **THEN** the docs check fails, naming `troupe-runner-ollama` and its tag, and saying to link its changelog

#### Scenario: A first release pull request
- **WHEN** a release pull request writes `plugins/source-github/CHANGELOG.md`, no `troupe-source-github-v*` tag exists
  yet, and the page names `troupe-source-github` without a link
- **THEN** the docs check passes

#### Scenario: No tags fetched
- **WHEN** the docs check runs in a clone with no tags
- **THEN** it fails, saying the check needs the release tags and how to fetch them

### Requirement: Runner READMEs name every pausing tool
Each runner README that says which pausing tools an actor on it can be offered SHALL name every tool an actor can
list in its `tools`. The docs check SHALL fail when one leaves a tool out, naming the README and the tool.

#### Scenario: A README that misses ask
- **WHEN** a runner's README says its pausing tools are `wait` and `wait-until`
- **THEN** the docs check fails, naming the README, `ask` and `wait-for`

### Requirement: Every runner has a first-run path that waits once
The first-run walkthrough SHALL give, for every runner troupe has, a section that sets up the example flow with
`troupe init --audition` (with `--runner` unless it's the default), says what to install and which credential or
model it needs, and runs `troupe perform review`, one `troupe diff` and one `troupe answer <performance> keep`. Each command SHALL run as written in the docs check, against a stand-in for the runner's service
or engine, and the check SHALL fail when a runner has no section.

#### Scenario: The Anthropic path runs as written
- **WHEN** the docs check runs each command of the `anthropic` runner's section, in order, in a new git repository,
  with a stand-in Messages API service in place of Claude's API that writes a file at each step
- **THEN** its `troupe perform review` exits 4, waiting at `approve` for `director`, and its `troupe answer
  <performance> keep` lands the work and exits 0

#### Scenario: The mistral.rs path runs as written
- **WHEN** the docs check runs each command of the `mistralrs` runner's section, in order, in a new git repository,
  with the engine stand-in in place of mistral.rs and its model, writing a file at each step
- **THEN** its `troupe perform review` exits 4, waiting at `approve` for `director`, and its `troupe answer
  <performance> keep` lands the work and exits 0

#### Scenario: Every runner's path waits once
- **WHEN** the docs check runs the section of each runner troupe has, against its stand-in, writing a file at each step
- **THEN** each section's `troupe perform review` exits 4 at `approve`, and its `troupe answer <performance> keep`
  exits 0 with the work in the theatre
- **AND** no section gives `troupe approve` or `troupe reject`

#### Scenario: A runner with no path
- **WHEN** troupe gains a runner and the first-run walkthrough has no section for it
- **THEN** the docs check fails, naming the runner and the page

### Requirement: The first run lets the work land without asking
The first-run walkthrough SHALL perform `lead` alone, saying first that its work lands at once by the landing check
and how to undo it (`git restore`, `git clean`, or `git stash --include-untracked`). A section, "Let it land without
asking", SHALL remove the flow's `approve` step and say a conflict still waits, for `director`. Its commands SHALL run
as written in the docs check.

#### Scenario: Performing lead alone runs as written
- **WHEN** the docs check runs the walkthrough's `troupe perform lead --direction "..."` with a direction whose changes
  apply cleanly
- **THEN** it exits 0, the work is beside the theatre's files, unstaged, and the landing's approvals hold troupe's
  `clean`

#### Scenario: Letting the flow land runs as written
- **WHEN** the docs check runs the section's commands, unsetting `flows.review.steps.approve` and
  `flows.review.steps.reviewer.next`, then `troupe perform review` again
- **THEN** each command exits 0, and the performance ends `completed` with its work in the theatre and no question
  asked

#### Scenario: No gate words
- **WHEN** a reader reads the first-run walkthrough
- **THEN** it names no gate, no approvers, no `troupe approve` and no `troupe reject`, and its old section "Keep clean
  work without asking" is gone

### Requirement: Approvals and decisions have one concept page
The user docs SHALL have `docs/the-company/approvals-and-decisions.md` in place of `gates-and-decisions.md`, which
SHALL be gone, with no page linking to it. It SHALL say an approval is a step whose exits are its outcomes, and that
troupe's landing check applies the whole diff, all or nothing, and records `clean` or `conflict` with the files.

#### Scenario: The page's example
- **WHEN** a reader reads the approvals page
- **THEN** it shows an approval step whose exits route to `land` and `discard`, and a landing's approvals such as
  `approve#1 keep (ada, director, holder)` then `troupe: clean`

#### Scenario: The landing conflict on the page
- **WHEN** a reader reads what the page says of a conflict
- **THEN** it says the conflict waits for `director`, anyone may settle it with `troupe accept` or `troupe discard`,
  and the landing's approvals list every exit chosen on its path and troupe's outcome

#### Scenario: A link to the old page
- **WHEN** a page links to `the-company/gates-and-decisions.md`
- **THEN** the docs check fails, naming the page and the link

### Requirement: A stagecraft page loops a flow until it's approved
The user docs SHALL have a stagecraft page that performs, on the scripted runner, a flow whose review step sends the
work back to its writer until it approves, showing each visit, the landing's approvals and the visit limit. The flows
concept page and the glossary's *visit* SHALL link it.

#### Scenario: What the page shows
- **WHEN** a reader follows the page
- **THEN** it shows a flow with `amend: write`, `troupe: step write (visit 2)` on standard error, `troupe status`
  naming `review (visit 2)` and each visit's exit, the landing's approvals in the event files listing `review` visit 1
  `amend` and visit 2 `approve`, and a rehearsal showing each step's visit limit and its source

#### Scenario: The limit
- **WHEN** a reader reaches the page's section on the visit limit
- **THEN** it shows a step with `visits: 2` whose third visit doesn't run, the routing step's exit `failed` with
  reason `visit-limit`, and how to settle the held work
