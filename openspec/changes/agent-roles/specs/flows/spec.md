## MODIFIED Requirements

### Requirement: A flow's steps must be performable
Config SHALL refuse a flow with no steps, a step naming a performer that is neither an actor nor a role config has,
and a step whose actor works in the theatre, naming the flow, the step and the rule. Removing an actor or role a flow
names, or setting the actor to work in the theatre, SHALL be refused the same way. A merge that leaves any of these
SHALL be a conflict. The same actor or role MAY perform more than one step.

#### Scenario: An actor that doesn't exist
- **WHEN** a person sets a flow whose step `write` has `performer: nobody`
- **THEN** it is refused, naming the flow, the step `write` and that no actor or role `nobody` exists, and nothing is
  recorded

#### Scenario: Removing an actor a flow uses
- **WHEN** a person runs `troupe config unset actors.writer` while a step of the flow `review` has `performer: writer`
- **THEN** it is refused, naming `review` and its step, and nothing is recorded

#### Scenario: A step working in the theatre
- **WHEN** a person sets a flow whose step's performer is an actor with `workspace: theatre`
- **THEN** it is refused, naming the step and the actor's workspace

#### Scenario: Removing a role a step performs
- **WHEN** a person runs `troupe config unset roles.editor` while the step `review` has `performer: editor`
- **THEN** it is refused, naming the flow and its step `review`, and nothing is recorded

#### Scenario: The same actor twice
- **WHEN** a person sets a flow whose steps `draft` and `redraft` both have `performer: writer`
- **THEN** config holds the flow

### Requirement: Perform names each step as it starts
For a flow, `perform` SHALL send the performance's start once, naming the flow and its number of steps, then each
step's run id and step id as the step starts. The CLI SHALL write `troupe: performance <id> (<flow>, <n> steps)
starting`, then `troupe: step <step id>: run <id> starting` for each step, with no step number, and `(<agent>, as
<role>)` after `starting` for a role's step. A one-actor perform's line SHALL name no step.

#### Scenario: Progress through a flow
- **WHEN** a person performs the flow `review` (`write`, then `review`)
- **THEN** standard error names the performance and `review, 2 steps`, then `step write`, then `step review`, each
  with its run id

#### Scenario: Progress through a role's step
- **WHEN** `claude-editor` holds `[editor]` and a person performs the flow `publish` whose step `review` has
  `performer: editor`
- **THEN** standard error reads `troupe: step review: run <id> starting (claude-editor, as editor)`, then the rest of
  the line as for any step

#### Scenario: Progress through a tool step
- **WHEN** a person performs the flow `write`, `pause` (wait 10m), `review`
- **THEN** standard error names `step pause` with its run id

#### Scenario: One actor
- **WHEN** a person runs `troupe perform writer`
- **THEN** standard error's run line names no step

## ADDED Requirements

### Requirement: A role's agent works in a worktree
A step whose performer is a role SHALL be refused when the agent holding it works in the theatre, naming the step,
the role, the agent and its workspace, as for an actor performer. Setting that agent to work in the theatre SHALL be
refused the same way.

#### Scenario: A role whose agent works in the theatre
- **WHEN** `claude-editor` holds `[editor]` and has `workspace: theatre`, and a person sets a flow whose step `review`
  has `performer: editor`
- **THEN** it is refused, naming the step, the role `editor`, its agent `claude-editor` and the agent's workspace


### Requirement: A role's step runs the agent that holds it
A step whose `performer` is a role SHALL run the one agent that holds it exactly as a step naming that agent would:
its runner, options, character, effects, outputs, tools and limits, with the step's own `direction`, `timeout` and
`tools`, and the step's exits on its `Finish` tool. The agent SHALL be the one that held the role when the
performance started, whatever config says later.

#### Scenario: An agent's role in a flow
- **WHEN** `claude-editor` holds `[editor]`, and a person performs the flow `publish` whose step `review` has
  `performer: editor` and `next: {approve: land, amend: write}`
- **THEN** the step's run is a run of `claude-editor`, offered `Finish` with the exits `approve` and `amend`

#### Scenario: The role passes to another agent mid-performance
- **WHEN** a performance of `publish` is waiting at its step `write`, and a person moves `editor` from
  `claude-editor` to `gpt-editor` in one change
- **THEN** when the performance carries on, its step `review` still runs `claude-editor`

### Requirement: A role's step records the role on its exit
A role's step's `Run.Exited` SHALL record its `role` and `holder: true`, whoever took the exit: its lineage SHALL name
the agent when the agent chose the exit, and troupe when troupe took `failed` or `timeout`. A step whose performer is
an actor SHALL record neither.

#### Scenario: The agent chooses
- **WHEN** at the role step `review` (performer `editor`, held by `claude-editor`) the agent calls `Finish` with
  `approve` and its run succeeds
- **THEN** `Run.Exited` records exit `approve`, role `editor` and `holder: true`, and its lineage actor is the agent
  `claude-editor`

#### Scenario: troupe takes timeout
- **WHEN** the run at the role step `review` times out
- **THEN** `Run.Exited` records exit `timeout`, role `editor` and `holder: true`, and its lineage actor is troupe

#### Scenario: An actor step
- **WHEN** the step `write` with `performer: writer` exits `done`
- **THEN** its `Run.Exited` has no `role` and no `holder`

### Requirement: Rehearsal names a role's step's role and agent
Rehearsing a flow SHALL show, for each step whose performer is a role, the role and the agent that holds it, beside
the agent's own rehearsal.

#### Scenario: Rehearsing a role's step
- **WHEN** `claude-editor` holds `[editor]` and a person runs `troupe perform publish --rehearse`, whose step `review`
  has `performer: editor`
- **THEN** the step `review` shows `performer: editor (held by agent claude-editor)` and `claude-editor`'s runner,
  stage and effects, and nothing is recorded
