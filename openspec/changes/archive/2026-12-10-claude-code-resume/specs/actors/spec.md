## MODIFIED Requirements

### Requirement: An actor offered tools runs on a runner that can resume
Performing an actor that is offered a pausing tool, on a runner that can't resume, SHALL be refused before anything
is recorded, by `perform` and by `perform --rehearse`, with `actor.cannot-pause`, naming the actor, its runner and the
tools.

#### Scenario: A Claude Code actor offered wait
- **WHEN** `reviewer` runs on `claude-code`, lists `tools: [wait]`, and a person runs `troupe perform reviewer
  --rehearse`
- **THEN** it isn't refused, since the Claude Code runner can resume

#### Scenario: An actor offered wait on a runner that can't resume
- **WHEN** `reviewer` runs on a runner that doesn't accept `resume`, lists `tools: [wait]`, and a person runs
  `troupe perform reviewer --rehearse`
- **THEN** it is refused with `actor.cannot-pause`, naming `reviewer`, its runner and `wait`, and nothing is recorded

#### Scenario: The same actor in a flow step that lists no tools
- **WHEN** a flow's step names `reviewer` and sets `tools: []`
- **THEN** performing the flow isn't refused for `reviewer`'s tools
