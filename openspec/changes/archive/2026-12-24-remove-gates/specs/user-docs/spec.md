## MODIFIED Requirements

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

### Requirement: A page's prerelease flag says whether it describes unbuilt behaviour
A page that describes any behaviour troupe doesn't have yet SHALL set `prerelease: true`. A page that describes only
what troupe does today SHALL set `prerelease: false`. The glossary defines words rather than behaviour, and SHALL set
`prerelease: false`.

#### Scenario: The glossary
- **WHEN** the glossary defines approval and landing check before a release has them
- **THEN** it still sets `prerelease: false`

## ADDED Requirements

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

## REMOVED Requirements

### Requirement: The first run has a path for every runner
**Reason**: Each runner's section waited at two gates and answered with `troupe approve` (#898 removes gates). Replaced
by "Every runner has a first-run path that waits once".
**Migration**: None needed: the page's sections give one `troupe answer <performance> keep`.

### Requirement: The first run answers its gate and says how to drop the wait
**Reason**: Gates and approvers go (#898). Replaced by "The first run lets the work land without asking" and the
first run's single answer at `approve`.
**Migration**: None needed: the page shows `troupe answer <performance> keep`, and removing the `approve` step in place
of unsetting approvers.
