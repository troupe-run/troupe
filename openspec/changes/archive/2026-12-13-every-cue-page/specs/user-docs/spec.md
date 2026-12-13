## ADDED Requirements

### Requirement: A stagecraft page walks one flow through every cue
The user docs SHALL have a stagecraft page that builds one flow in a new git repository, on the scripted runner, and
performs it to the end. The flow SHALL raise every kind of cue: a `wait` step whose input names an earlier actor's
declared output, an `ask` step, a `wait-for` step on a pull request, an agent waiting mid-step, and a gate that waits
for `director`.

#### Scenario: The commands the page shows
- **WHEN** a reader follows the page
- **THEN** it shows `troupe status` while the flow waits, `troupe resume --now --reason`, `troupe question`, a wrong
  answer refused with its fix, `troupe answer`, `troupe diff` while the flow is paused, a `troupe resume` refused
  while the pull request is open, `troupe approve`, and `troupe discard` ending a second performance

#### Scenario: What a real wait-for needs
- **WHEN** a reader reads the page's `wait-for` section
- **THEN** it says a real run needs a pull request in a repository on GitHub, and a token from `gh auth login` or
  `GITHUB_TOKEN`

#### Scenario: The page runs as written
- **WHEN** the docs check runs each command the page gives, in order, in a new git repository with no `claude` on the
  path, with the `github` source pointed at a stand-in for GitHub through `TROUPE_SOURCE_GITHUB_ENDPOINT`
- **THEN** the page's commands are exactly the ones the check runs, each exits with the code the page says, and the
  approve lands both actors' work in the theatre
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

### Requirement: The glossary links the every-cue page
The glossary's meanings for cue, question and waiting SHALL each link to the page that walks one flow through every
cue.

#### Scenario: The glossary's cue row
- **WHEN** a reader reads the glossary's meaning for cue
- **THEN** it links to the every-cue page
