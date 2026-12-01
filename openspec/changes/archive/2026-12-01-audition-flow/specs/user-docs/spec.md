## MODIFIED Requirements

### Requirement: The first run leads with Claude Code and your own direction
The first-run walkthrough SHALL start from `troupe init --audition` in the reader's own repository, have them write
the `lead` actor's character into its file, and run `troupe perform review` with a `--direction` they type. Each
command it gives SHALL run as written in the docs check, with a stand-in `claude`.

#### Scenario: The Claude Code walkthrough runs as written
- **WHEN** the docs check runs each command the walkthrough gives, in order, in a git repository with a commit, with a
  stand-in `claude` on the path
- **THEN** `troupe init --audition` exits 0, and the `troupe perform review --direction "..."` it gives prints
  `run <id> succeeded` for `reviewer`'s run and exits 4, waiting at `reviewer`'s gate for `director`
- **AND** the `troupe status`, `troupe logs --follow`, `troupe diff` and `troupe approve` it gives each exit 0 for that
  performance, and the approve lands the flow's work in the theatre

#### Scenario: The walkthrough's steps are the ones init prints
- **WHEN** the docs check compares the walkthrough's commit and allow commands with what `troupe init --audition`
  prints
- **THEN** they are the same commands

### Requirement: The first run has an offline path with the scripted runner
The first-run walkthrough SHALL give a way to try troupe with no account and no network: `troupe init --audition
--runner scripted` in a new repository, then the same steps. Each command it gives SHALL run as written in the docs
check, with no `claude` on the path.

#### Scenario: The offline walkthrough runs as written
- **WHEN** the docs check runs each command of the offline path, in order, in a new git repository with no `claude`
  on the path
- **THEN** its `troupe perform review` prints `run <id> succeeded` and exits 4, waiting at `reviewer`'s gate for
  `director`
- **AND** `troupe approve` on the performance lands the file both steps wrote, with `reviewer`'s content

### Requirement: The first run has a path for every runner
The first-run walkthrough SHALL give, for every runner troupe has, a section that sets up the example flow on it with
`troupe init --audition` (naming the runner with `--runner` unless it's the default) and runs `troupe perform review`,
saying what to install and which credential or model it needs. Each command a section gives SHALL run as written in the
docs check, against a stand-in for the runner's service or engine. The docs check SHALL fail when a runner troupe has has no section.

#### Scenario: The Anthropic path runs as written
- **WHEN** the docs check runs each command of the `anthropic` runner's section, in order, in a new git repository,
  with a stand-in Messages API service in place of Claude's API that writes a file at each step
- **THEN** its `troupe perform review` prints `run <id> succeeded` and exits 4, waiting at `reviewer`'s gate for
  `director`, and `troupe approve` on the performance lands the work

#### Scenario: The mistral.rs path runs as written
- **WHEN** the docs check runs each command of the `mistralrs` runner's section, in order, in a new git repository,
  with the engine stand-in in place of mistral.rs and its model, writing a file at each step
- **THEN** its `troupe perform review` prints `run <id> succeeded` and exits 4, waiting at `reviewer`'s gate for
  `director`, and `troupe approve` on the performance lands the work

#### Scenario: Every runner's path reaches the reviewer's gate
- **WHEN** the docs check runs the section of each runner troupe has, against its stand-in, writing a file at each step
- **THEN** each section's `troupe perform review` exits 4 at `reviewer`'s gate, and `troupe approve` on the
  performance exits 0 with the work in the theatre

#### Scenario: A runner with no path
- **WHEN** troupe gains a runner and the first-run walkthrough has no section for it
- **THEN** the docs check fails, naming the runner and the page

### Requirement: The first run answers its gate and says how to drop the wait
The first-run walkthrough SHALL have the reader see the flow's diff and answer its gate with `troupe approve`, saying
`troupe reject` throws the work away. It SHALL then perform `lead` alone, say that an actor with no approvers set keeps
clean work without waiting, and how to drop the wait: unset `actors.lead.approvers`. Its commands SHALL run as written in the docs check.

#### Scenario: The walkthrough approves
- **WHEN** a reader reads the first-run walkthrough's sections on the flow's work and its gate
- **THEN** they give `troupe diff <performance>` and `troupe approve <performance>`, name
  `troupe reject <performance>`, and don't give `troupe accept`

#### Scenario: Dropping the wait runs as written
- **WHEN** the docs check runs the walkthrough's `troupe perform lead`, then its command to drop the wait, then
  performs `lead` again with a direction whose changes apply cleanly
- **THEN** the first `troupe perform lead` exits 4 at `lead`'s gate, the command exits 0, and the second
  `troupe perform lead` keeps its changes, approved by `troupe`, and exits 0

### Requirement: The first run says exit 4 is waiting, not failure
The first-run walkthrough SHALL say plainly that when `troupe perform` exits 4, the run succeeded and its work waits for
you at its gate, and that 4 isn't a failure. It SHALL agree with the CLI reference's exit-code table, which names 4
as `WAITING`.

#### Scenario: A reader sees exit 4
- **WHEN** a reader reaches the part of the first-run walkthrough where `troupe perform review` ends
- **THEN** it says the run succeeded, that exit 4 means its work waits for you, and that it isn't a failure
- **AND** the CLI reference's exit-code table gives 4 as `WAITING`, a run that succeeded with work waiting at its gate

## ADDED Requirements

### Requirement: The first run follows the flow and reads its lineage
The first-run walkthrough SHALL say the flow's steps and gates, show where a performance is with `troupe status` and
`troupe logs <performance> --follow`, and read its lineage with `troupe status <performance>` and
`troupe logs <performance>`: who started each run, each step's approvers and where they came from, and who passed
each gate. It SHALL no longer say flows aren't built.

#### Scenario: Reading back an approved flow
- **WHEN** the docs check runs the walkthrough's lineage commands after its `troupe approve`
- **THEN** each exits 0, `troupe status <performance>` shows the performance `completed` with both steps, and
  `troupe logs <performance>` shows `lead`'s gate approved by `troupe` and `reviewer`'s approved as `director`

#### Scenario: No page says flows aren't built
- **WHEN** a reader reads the first-run walkthrough's opening
- **THEN** it says a first performance runs a flow, and doesn't say flows come later
