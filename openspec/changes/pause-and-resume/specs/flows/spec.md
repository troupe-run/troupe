# Spec Delta

## MODIFIED Requirements

### Requirement: A flow is a config kind of its own
Config SHALL have a kind `flows`, beside actors and runtimes: `flows.<name>` holds `steps`, an ordered list. Each step
SHALL name an `actor`, and MAY give its own `direction` (text) and `approvers` (as an actor's), or name a `tool`, with
its inputs in `with` (spec: tools). A flow's name SHALL follow the actor name rule. Config commands SHALL set, get,
unset and rename flows as they do actors.

#### Scenario: A flow set by command
- **WHEN** a person runs `troupe config set 'flows.review.steps=[{"actor": "writer"}, {"actor": "reviewer", "direction": "review what the writer changed"}]'`
- **THEN** config holds the flow `review` with those two steps, in that order

#### Scenario: A step's approvers
- **WHEN** a flow's second step sets `approvers: [director]`
- **THEN** config holds it, checked by the same rules as an actor's approvers

#### Scenario: A tool step set by command
- **WHEN** a person runs `troupe config set 'flows.review.steps=[{"actor": "writer"}, {"tool": "wait", "with": {"for": "10m"}}, {"actor": "reviewer"}]'`
- **THEN** config holds the flow `review` with those three steps, the second a tool step

### Requirement: Performing a flow runs its steps in order
`troupe perform <name>` SHALL perform the flow when `<name>` is a flow, recording one performance whose steps are the
flow's steps, and running each step, an actor's or a tool's, as a run, one after another, until the last step's gate,
a gate that waits, a pause, or a step that doesn't succeed. A rehearsal SHALL check every step, show each step as its
run would start, and run nothing; one refusal refuses the whole flow.

#### Scenario: A flow that runs to the end
- **WHEN** a person performs the flow `review` (writer, reviewer), each run succeeds and troupe approves each gate
- **THEN** one performance is recorded with two steps, writer's run is step 1 and reviewer's is step 2, and the
  performance ends `completed`

#### Scenario: A rehearsal shows every step
- **WHEN** a person rehearses the flow `review` (writer, then reviewer with approvers `[director]`)
- **THEN** it shows both steps, each with its actor, runner, effects, workspace and approvers, reviewer's approvers
  `director` from the step, and nothing is recorded

#### Scenario: A rehearsal with one refused step
- **WHEN** a person rehearses a flow whose second step's runtime has no credential
- **THEN** it is refused with that step's error, and no performance or run is recorded

#### Scenario: A flow that pauses
- **WHEN** a person performs the flow writer, wait 10m, reviewer, and writer succeeds
- **THEN** step 2's run pauses, reviewer doesn't start, and the performance has no end

#### Scenario: A flow of tools alone
- **WHEN** a person performs a flow whose only step is wait 0s
- **THEN** the wait ends at once, and the performance ends `completed` with nothing to keep

### Requirement: Perform names each step as it starts
For a flow, `perform` SHALL send the performance's start once, naming the flow and its number of steps, then each
step's run id, step number and actor or tool as the step starts. The CLI SHALL write `troupe: performance <id>
(<flow>, <n> steps) starting`, then `troupe: step <k>/<n> <actor or tool>: run <id> starting` for each step.

#### Scenario: Progress through a flow
- **WHEN** a person performs the flow `review` (writer, reviewer)
- **THEN** standard error names the performance and `review, 2 steps`, then `step 1/2 writer`, then `step 2/2
  reviewer`, each with its run id

#### Scenario: Progress through a tool step
- **WHEN** a person performs the flow writer, wait 10m, reviewer
- **THEN** standard error names `step 2/3 wait` with its run id

### Requirement: A step is told the performance's direction, its own, and the step before
A step's direction SHALL hold, in order: the performance's direction; the step's own direction, when it has one; the
previous step's brief in full (an actor's outcome, files changed and final message, or a tool's inputs and output);
and one line for each earlier step, naming its actor or tool, its outcome, an actor's number of files and where its
history files are. It SHALL be stored by reference as any direction is. A first step SHALL be told what a run is told
today.

#### Scenario: The third step's direction
- **WHEN** a flow of writer, reviewer, tester performs with direction `add a --json flag`, reviewer's step direction is
  `review what the writer changed`, and tester starts
- **THEN** tester's direction holds `add a --json flag`, reviewer's full brief, and one line each for writer and
  reviewer

#### Scenario: The step after a tool
- **WHEN** a flow of writer, wait 10m, reviewer resumes and reviewer starts
- **THEN** reviewer's direction holds the wait's brief in full, and one line each for writer and the wait

### Requirement: Earlier steps' history is readable in each step's worktree
Before a step's runner starts, its worktree SHALL hold `.troupe/performance/<n>-<actor or tool>/` for each earlier
step, with `brief.md`, `changes.diff` (an actor step's diff, when it had changes), `output.json` (a tool step's output)
and `log.md` (its log as `troupe logs` shows it, credentials masked). No tool SHALL change them, and they SHALL NOT be
part of any diff.

#### Scenario: Reading an earlier step's diff
- **WHEN** tester, step 3, reads `.troupe/performance/1-writer/changes.diff`
- **THEN** it reads writer's diff

#### Scenario: History isn't a change
- **WHEN** a step ends having changed only `src/a.txt`
- **THEN** its diff names `src/a.txt` alone

#### Scenario: A tool step's history
- **WHEN** reviewer, step 3 after a wait, lists `.troupe/performance/2-wait/`
- **THEN** it finds `brief.md`, `output.json` and `log.md`, and no `changes.diff`

### Requirement: A flow's next move is decided over its positions
What a step's end records with it, troupe's turn at the last gate, and whether the next step starts SHALL be decided by
the flow's decider, over the places the flow is at: one, for a sequence. A later kind of flow SHALL add places, phases
and rows to that decider, not checks beside it. A step paused on a cue SHALL be one of its phases, and resume one of
its commands.

#### Scenario: A middle step troupe passes
- **WHEN** step 1 of 2 ends with changes and troupe is its first approver
- **THEN** its end and troupe's approval are recorded in one batch, and step 2 starts on its work

#### Scenario: Ctrl-C between steps
- **WHEN** a person presses Ctrl-C after step 1's end, before step 2 starts
- **THEN** step 2 doesn't start, and the performance ends `cancelled`

#### Scenario: perform leaving a flow with an error
- **WHEN** step 2's worktree can't be made, and perform fails with that error
- **THEN** the error's fix also names `troupe accept <performance>` and `troupe discard <performance>`, which settle
  step 1's work

#### Scenario: A tool step's end lets the flow go on
- **WHEN** a wait step of a three-step flow ends
- **THEN** step 3 starts on the work so far, and no gate is recorded for the wait

## ADDED Requirements

### Requirement: Only a flow's actor steps are checked as actors
The rules for a step's actor (it exists, and it doesn't work in the theatre) SHALL apply to actor steps alone. A tool
step SHALL be checked against its tool's declaration instead (spec: tools).

#### Scenario: A flow of a wait alone
- **WHEN** a person sets a flow whose only step is `{tool: wait, with: {for: 1h}}`
- **THEN** config holds the flow

### Requirement: A flow with actor steps ends with one
A flow's work lands at its last actor step's gate, so a flow that has an actor step SHALL end with one: a tool step
after its last actor step SHALL be refused, naming the flow and the step. A flow of tool steps alone has no work and
no gate.

#### Scenario: A wait after the last actor
- **WHEN** a person sets the flow writer, wait 10m
- **THEN** it is refused, naming step 2 and that a tool step can't come after the flow's last actor step
