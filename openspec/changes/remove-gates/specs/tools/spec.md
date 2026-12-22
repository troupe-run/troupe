## MODIFIED Requirements

### Requirement: A step names an actor or a tool
A flow's step SHALL name exactly one of `actor` or `tool`. A tool step's inputs SHALL be in `with`, a map from input
name to its value as written, or to a reference (spec: step-references). A tool step SHALL NOT have `direction` or
`approvers`. A step breaking any of these SHALL be refused, naming the flow, the step and the rule.

#### Scenario: A flow with a tool step
- **WHEN** a person sets the flow `review` with steps writer, `{tool: wait, with: {for: 10m}}`, reviewer
- **THEN** config holds the flow with three steps, the second a tool step

#### Scenario: Both actor and tool
- **WHEN** a person sets a flow whose step has both `actor: writer` and `tool: wait`
- **THEN** it is refused, naming the step and that a step names exactly one of actor or tool

#### Scenario: Approvers on a tool step
- **WHEN** a person sets a flow whose tool step has `approvers: [director]`
- **THEN** it is refused, naming the step and that a step has no approvers: an approval is a step whose exits are its
  outcomes

#### Scenario: A tool step whose input is a reference
- **WHEN** a person sets a flow declaring `delay`, a duration, with the step `{tool: wait, with: {for: {input: delay}}}`
- **THEN** config holds the flow, the step's `for` a reference to the input `delay`

### Requirement: A tool step is a run with no runner
A tool step SHALL be a run of its own, recorded from its start to its end like an actor's, that troupe runs itself:
with no runner, stage or worktree. Its start SHALL name the tool and its inputs as recorded values (typed, or shaped
by their schema), not an actor. It SHALL change no files.

#### Scenario: A tool step's run
- **WHEN** a flow's step 2 is `wait` for `0s` and the performance runs it
- **THEN** step 2's run records a start naming `wait` and `for` as 0 seconds, and an end, with no runner or worktree

#### Scenario: An ask step's run
- **WHEN** a flow's step 1 is `ask` and the performance runs it
- **THEN** step 1's run records a start naming `ask` and its headline and answer type as shaped values, with no
  runner or worktree

### Requirement: An actor's rehearsal shows only its run
A rehearsal of an actor, or of a flow of actor steps only, SHALL show only what an actor's run would start with:
none of a tool step's fields.

#### Scenario: An actor-only flow
- **WHEN** a person rehearses a flow of two actor steps
- **THEN** each step shows its actor, runner, stage, effects, effect check, config, character, direction,
  workspace, runtime and passthrough, with no approvers, and no step id, role, time limit or source
