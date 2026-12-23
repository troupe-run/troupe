# init Specification

## Purpose

Capability: `cap:cli`, `cap:theatre`

`troupe init`: making a theatre in the current directory of a repository, refusing where one exists or outside a
repository, and, with an audition, naming its runner, warming its engine, defining working example actors and a flow,
and printing the next steps.

## Requirements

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

### Requirement: Init's audition runner is named with --runner
`troupe init --audition --runner <runner>` SHALL define the example actors and flow for that runner. Claude Code SHALL be the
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
- **THEN** it shows `.troupe/`, its git files, the actor and flow files, and the change's entries for both actors and
  the flow
- **AND** no `.troupe/` is made, and the exit code is the "would change" code

#### Scenario: Rehearsing where a theatre exists
- **WHEN** a person runs `troupe init --rehearse` in a directory that holds `.troupe/`
- **THEN** it exits with the code of `theatre.exists`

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

### Requirement: An audition defines working example actors and a flow
`troupe init --audition` SHALL make the theatre as `troupe init` does, and SHALL define the example actors `lead` and
`reviewer` and the flow `review` in the same command. On success it SHALL print the actors, their runner, the flow's
steps, the files written, and the next steps. When the actors have characters, it SHALL say to change them by editing
their `.md` files in `.troupe/actors/`.

#### Scenario: An audition with the default runner
- **WHEN** a person runs `troupe init --audition` in a fresh git repository
- **THEN** `lead`'s and `reviewer`'s files in `.troupe/actors/` name the runner `claude-code` and hold their
  characters, and `.troupe/flows/review.yaml` holds the flow
- **AND** standard output names `lead`, `reviewer`, `claude-code`, the flow `review` as `lead`, then `reviewer`, then
  `approve`, and every file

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
- **THEN** the rehearsal shows the three steps with their exits, `approve`'s `keep` going to `land` and `throw-away`
  to `discard`, shows no approvers, and records nothing

### Requirement: Init prints the next steps for its audition and its one wait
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
- **THEN** the `troupe perform review` it printed runs `lead` then `reviewer`, both `succeeded`, with no wait between
  them, waits at `approve` for `director`, and exits 4
- **AND** `troupe answer` on the performance with `keep` then lands the flow's work in the theatre and exits 0

#### Scenario: The printed steps work with Claude Code
- **WHEN** a person with Claude Code installed and logged in runs `troupe init --audition` in an empty git
  repository, then each printed step in order
- **THEN** the `troupe perform review` it printed runs both steps, waits at `approve` for `director`, and exits 4

#### Scenario: The perform step names the approval step
- **WHEN** a person runs `troupe init --audition`
- **THEN** the perform step's note says `lead` runs first and its work goes on to `reviewer`, that the flow then waits
  at `approve` for the person, names `troupe diff` and `troupe answer` with `keep` and `throw-away`, and names neither
  `troupe approve` nor `troupe reject`
- **AND** it says `troupe perform lead` runs `lead` alone and lands its work at once

#### Scenario: The note follows the flow in the result
- **WHEN** an `init` result's flow has no ask step, only actor steps
- **THEN** the note says the flow's work lands when its last step ends, and names no answer
