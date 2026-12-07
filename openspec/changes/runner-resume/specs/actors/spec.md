## ADDED Requirements

### Requirement: An actor lists the pausing tools it's offered mid-step
An actor MAY have `tools`: a list of tool names, each at most once, that its runs are offered to call mid-step. With
no list, its runs SHALL be offered no pausing tool. In this release `wait` and `wait-until` can be listed.

#### Scenario: A tester that can wait
- **WHEN** a person sets `actors.tester.tools` to `[wait]`
- **THEN** `tester`'s runs are offered `wait` mid-step, and not `wait-until`

#### Scenario: No list
- **WHEN** an actor has no `tools`
- **THEN** its runs are offered no pausing tool

### Requirement: An actor's tools list is checked when it's set
Setting an actor's `tools` SHALL be refused, recording nothing, for a name troupe has no tool for, one that can't be
called mid-step yet, or a name listed twice. The refusal SHALL name the path, the name and the tools that can be
listed.

#### Scenario: A tool troupe doesn't have
- **WHEN** a person sets `actors.tester.tools` to `[run]`
- **THEN** it is refused, naming `actors.tester.tools`, `run`, and `wait` and `wait-until`

#### Scenario: A tool that can't be called mid-step yet
- **WHEN** a person sets `actors.tester.tools` to `[ask]`
- **THEN** it is refused, saying `ask` can't be called mid-step yet and naming `wait` and `wait-until`

#### Scenario: A tool listed twice
- **WHEN** a person sets `actors.tester.tools` to `[wait, wait]`
- **THEN** it is refused, naming `wait` as listed twice

### Requirement: An actor offered tools runs on a runner that can resume
Performing an actor that is offered a pausing tool, on a runner that can't resume, SHALL be refused before anything
is recorded, by `perform` and by `perform --rehearse`, with `actor.cannot-pause`, naming the actor, its runner and the
tools.

#### Scenario: A Claude Code actor offered wait
- **WHEN** `reviewer` runs on `claude-code`, lists `tools: [wait]`, and a person runs `troupe perform reviewer
  --rehearse`
- **THEN** it is refused with `actor.cannot-pause`, naming `reviewer`, `claude-code` and `wait`, and nothing is
  recorded

#### Scenario: The same actor in a flow step that lists no tools
- **WHEN** a flow's step names `reviewer` and sets `tools: []`
- **THEN** performing the flow isn't refused for `reviewer`'s tools
