## MODIFIED Requirements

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

### Requirement: The reference pages generate what has a source
The user docs SHALL generate these regions: the CLI's commands, arguments, options and help text from the CLI's own
definitions; the exit codes from the exit-code enum; every event troupe records, with its fields and their
descriptions, from `protocol/schemas/events/`; the config schema from `protocol/schemas/`; and, on the build-a-flow
page, every tool troupe has, with each of its inputs and outputs and their descriptions, from the tools' own
declarations.

#### Scenario: The events page
- **WHEN** a reader opens the events page
- **THEN** it lists every event schema under `protocol/schemas/events/`, each with every field its schema defines

#### Scenario: The tools' outputs
- **WHEN** a reader looks up what a `wait-until` step hands on
- **THEN** the build-a-flow page's tools region lists `until`, `due`, `resumed` and `early`, each with its description

#### Scenario: A new tool output
- **WHEN** a change adds an output to a tool's declaration and doesn't regenerate the build-a-flow page
- **THEN** the docs check fails, naming `docs/stagecraft/build-a-flow.md`, the tools region, and the command to run

## ADDED Requirements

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
