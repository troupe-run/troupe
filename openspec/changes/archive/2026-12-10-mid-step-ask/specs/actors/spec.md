## MODIFIED Requirements

### Requirement: An actor lists the pausing tools it's offered mid-step
An actor MAY have `tools`: a list of tool names, each at most once, that its runs are offered to call mid-step. With
no list, its runs SHALL be offered no pausing tool. In this release `wait`, `wait-until` and `ask` can be listed.

#### Scenario: A tester that can wait
- **WHEN** a person sets `actors.tester.tools` to `[wait]`
- **THEN** `tester`'s runs are offered `wait` mid-step, and not `wait-until`

#### Scenario: A writer that can ask
- **WHEN** a person sets `actors.writer.tools` to `[ask]`
- **THEN** `writer`'s runs are offered `ask` mid-step

#### Scenario: No list
- **WHEN** an actor has no `tools`
- **THEN** its runs are offered no pausing tool

### Requirement: An actor's tools list is checked when it's set
Setting an actor's `tools` SHALL be refused, recording nothing, for a name troupe has no tool for, one that can't be
called mid-step yet, or a name listed twice. The refusal SHALL name the path, the name and the tools that can be
listed.

#### Scenario: A tool troupe doesn't have
- **WHEN** a person sets `actors.tester.tools` to `[run]`
- **THEN** it is refused, naming `actors.tester.tools`, `run`, and `wait`, `wait-until` and `ask`

#### Scenario: A tool that can't be called mid-step yet
- **WHEN** a person sets `actors.tester.tools` to `[wait-for]`
- **THEN** it is refused, saying `wait-for` can't be called mid-step yet and naming `wait`, `wait-until` and `ask`

#### Scenario: A tool listed twice
- **WHEN** a person sets `actors.tester.tools` to `[wait, wait]`
- **THEN** it is refused, naming `wait` as listed twice

## ADDED Requirements

### Requirement: An actor sets the role and limit of the questions its agent asks
An actor MAY have `questions`: `to`, the role its agent's questions go to; `timeout`, a duration longer than zero or
`never`; and `onTimeout`, `recommendation` or `fail`. Each SHALL override the theatre's setting of the same name for
the questions its agent asks mid-step, and none of them SHALL apply to a flow's `ask` step.

#### Scenario: Setting an actor's limit
- **WHEN** a person runs `troupe config set actors.writer.questions.timeout=2d`
- **THEN** config's `actors.writer.questions.timeout` is `2d`, and writer's questions have that limit

#### Scenario: A flow's ask step isn't the actor's
- **WHEN** writer's actor sets `questions.timeout` to `2d`, and a flow's `ask` step after writer has no `timeout`
- **THEN** the `ask` step's question takes the theatre's limit, not writer's

### Requirement: An actor offered ask runs on a runner that can resume
Performing an actor offered `ask` on a runner that can't resume SHALL be refused before anything is recorded, by
`perform` and `perform --rehearse`, with `actor.cannot-pause`, as for any pausing tool.

#### Scenario: An actor offered ask on a runner that can't resume
- **WHEN** `reviewer` runs on a runner that can't resume, lists `tools: [ask]`, and a person runs `troupe perform
  reviewer --rehearse`
- **THEN** it is refused with `actor.cannot-pause`, naming `reviewer`, its runner and `ask`, and nothing is recorded

#### Scenario: A Claude Code actor offered ask
- **WHEN** `reviewer` runs on `claude-code`, which can resume, lists `tools: [ask]`, and a person runs `troupe perform
  reviewer --rehearse`
- **THEN** it isn't refused: its agent is offered `ask` as on any runner that can resume
