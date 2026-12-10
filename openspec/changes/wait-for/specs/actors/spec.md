## REMOVED Requirements

### Requirement: An actor's tools list is checked when it's set
**Reason**: Its scenario "A tool that can't be called mid-step yet" no longer holds: every tool can be called mid-step once `wait-for` is.
**Migration**: Replaced by "An actor's tools list is checked against the tools an agent can call", which keeps the unknown-name and listed-twice refusals.

## MODIFIED Requirements

### Requirement: An actor lists the pausing tools it's offered mid-step
An actor MAY have `tools`: a list of tool names, each at most once, that its runs are offered to call mid-step. With
no list, its runs SHALL be offered no pausing tool. In this release `wait`, `wait-until`, `ask` and `wait-for` can
be listed.

#### Scenario: A tester that can wait
- **WHEN** a person sets `actors.tester.tools` to `[wait]`
- **THEN** `tester`'s runs are offered `wait` mid-step, and not `wait-until`

#### Scenario: A writer that can ask
- **WHEN** a person sets `actors.writer.tools` to `[ask]`
- **THEN** `writer`'s runs are offered `ask` mid-step

#### Scenario: A writer that can wait for its pull request
- **WHEN** a person sets `actors.writer.tools` to `[wait-for]`
- **THEN** `writer`'s runs are offered `wait-for` mid-step

#### Scenario: No list
- **WHEN** an actor has no `tools`
- **THEN** its runs are offered no pausing tool

## ADDED Requirements

### Requirement: An actor's tools list is checked against the tools an agent can call
Setting an actor's `tools` SHALL be refused, recording nothing, for a name troupe has no tool for, one that can't be
called mid-step, or a name listed twice. The refusal SHALL name the path, the name and the tools that can be listed.

#### Scenario: A tool troupe doesn't have
- **WHEN** a person sets `actors.tester.tools` to `[run]`
- **THEN** it is refused, naming `actors.tester.tools`, `run`, and `wait`, `wait-until`, `ask` and `wait-for`

#### Scenario: A tool listed twice
- **WHEN** a person sets `actors.tester.tools` to `[wait, wait]`
- **THEN** it is refused, naming `wait` as listed twice
