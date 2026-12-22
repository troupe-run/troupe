# Spec Delta

## MODIFIED Requirements

### Requirement: A flow is a config kind of its own
Config SHALL have a kind `flows`, beside actors and runtimes: `flows.<name>` holds `steps`, a map from a step's id to
the step. A step SHALL name a `performer` (an actor), and MAY give its own `direction`, `next`, `timeout`, `tools`
and `runs`, or name a `tool`, with `with` (spec: tools) and `next`. A flow's name SHALL follow the actor name rule.
Config commands SHALL set, get, unset and rename flows as they do actors, and a step or its field by its path.

#### Scenario: A flow set by command
- **WHEN** a person runs `troupe config set 'flows.review={"start": "write", "steps": {"write": {"performer":
  "writer", "next": "review"}, "review": {"performer": "reviewer", "direction": "review what the writer changed"}}}'`
- **THEN** config holds the flow `review`, starting at `write`, whose `write` step goes on to `review`

#### Scenario: One step set by its path
- **WHEN** the flow `review` exists and a person runs `troupe config set flows.review.steps.review.direction "check
  the tests"`
- **THEN** config holds that direction on the step `review`, and every other step is as it was

#### Scenario: A step's approvers
- **WHEN** a flow's step `review` sets `approvers: [director]`
- **THEN** it is refused, naming the step and saying its gate tries its actor's approvers

#### Scenario: A tool step set by command
- **WHEN** a person runs `troupe config set 'flows.review.steps.pause={"tool": "wait", "with": {"for": "10m"},
  "next": "review"}'` and `troupe config set flows.review.steps.write.next pause`
- **THEN** config holds the flow `review` with the tool step `pause` between `write` and `review`

### Requirement: A flow's steps must be performable
Config SHALL refuse a flow with no steps, a step naming a performer config has no actor for, and a step whose actor
works in the theatre, naming the flow, the step and the rule. Removing an actor a flow names, or setting it to work in
the theatre, SHALL be refused the same way. A merge that leaves any of these SHALL be a conflict. The same actor MAY
perform more than one step.

#### Scenario: An actor that doesn't exist
- **WHEN** a person sets a flow whose step `write` has `performer: nobody`
- **THEN** it is refused, naming the flow, the step `write` and that no actor `nobody` exists, and nothing is
  recorded

#### Scenario: Removing an actor a flow uses
- **WHEN** a person runs `troupe config unset actors.writer` while a step of the flow `review` has `performer: writer`
- **THEN** it is refused, naming `review` and its step, and nothing is recorded

#### Scenario: A step working in the theatre
- **WHEN** a person sets a flow whose step's performer is an actor with `workspace: theatre`
- **THEN** it is refused, naming the step and the actor's workspace

#### Scenario: The same actor twice
- **WHEN** a person sets a flow whose steps `draft` and `redraft` both have `performer: writer`
- **THEN** config holds the flow

### Requirement: Performing a flow runs its steps in order
`troupe perform <name>` SHALL perform the flow when `<name>` is a flow, recording one performance, and running its
steps from `start`, each the step its predecessor's `next` names, as a run, one after another, until a step with no
`next`, a gate that waits, a pause, or a step whose exit isn't `done`. A rehearsal SHALL check every step, show
`start` and each step as its run would start, with its performer or tool and its exits, and run nothing; one refusal
refuses the whole flow.

#### Scenario: A flow that runs to the end
- **WHEN** a person performs the flow `review` (`write`, then `review`), each run succeeds and troupe approves each
  gate
- **THEN** one performance is recorded, writer's run is the step `write` and reviewer's is the step `review`, each
  exits `done`, and the performance ends `completed`

#### Scenario: A rehearsal shows every step
- **WHEN** a person rehearses the flow `review` (`write` by writer, then `review` by reviewer, whose approvers are
  `[director]`)
- **THEN** it shows `start: write`, and both steps, each with its performer, runner, effects, workspace and
  approvers, `write`'s exits `done → review`, `failed` and `timeout` ending the performance, and `review`'s `done →
  lands`, and nothing is recorded

#### Scenario: A rehearsal with one refused step
- **WHEN** a person rehearses a flow whose second step's runtime has no credential
- **THEN** it is refused with that step's error, and no performance or run is recorded

#### Scenario: A flow that pauses
- **WHEN** a person performs the flow `write`, then `pause` (wait 10m), then `review`, and writer succeeds
- **THEN** `pause`'s run pauses, reviewer doesn't start, and the performance has no end

#### Scenario: A flow of tools alone
- **WHEN** a person performs a flow whose only step is `pause`, a wait of 0s
- **THEN** the wait ends at once, and the performance ends `completed` with nothing to keep

### Requirement: Perform names each step as it starts
For a flow, `perform` SHALL send the performance's start once, naming the flow and its number of steps, then each
step's run id and step id as the step starts. The CLI SHALL write `troupe: performance <id> (<flow>, <n> steps)
starting`, then `troupe: step <step id>: run <id> starting` for each step, with no step number. A one-actor perform's
line SHALL name no step.

#### Scenario: Progress through a flow
- **WHEN** a person performs the flow `review` (`write`, then `review`)
- **THEN** standard error names the performance and `review, 2 steps`, then `step write`, then `step review`, each
  with its run id

#### Scenario: Progress through a tool step
- **WHEN** a person performs the flow `write`, `pause` (wait 10m), `review`
- **THEN** standard error names `step pause` with its run id

#### Scenario: One actor
- **WHEN** a person runs `troupe perform writer`
- **THEN** standard error's run line names no step

### Requirement: Earlier steps' history is readable in each step's worktree
Before a step's runner starts, its worktree SHALL hold `.troupe/performance/<seq>-<step id>/` for each earlier step,
numbered in the order the steps ran, with `brief.md`, `changes.diff` (an actor step's diff, when it had changes),
`output.json` (a tool step's output) and `log.md` (its log as `troupe logs` shows it, credentials masked). No tool
SHALL change them, and they SHALL NOT be part of any diff.

#### Scenario: Reading an earlier step's diff
- **WHEN** the third step to run reads `.troupe/performance/1-write/changes.diff`
- **THEN** it reads the step `write`'s diff

#### Scenario: History isn't a change
- **WHEN** a step ends having changed only `src/a.txt`
- **THEN** its diff names `src/a.txt` alone

#### Scenario: A tool step's history
- **WHEN** the step `review`, run after `write` and the wait `pause`, lists `.troupe/performance/2-pause/`
- **THEN** it finds `brief.md`, `output.json` and `log.md`, and no `changes.diff`

### Requirement: Every earlier step reads back the same way, whatever its kind
Each earlier step's history folder SHALL also hold `step.json`: its step id, its `seq`, its kind (`actor` or `tool`),
its performer or its tool, its inputs and outputs as typed values as recorded, its status (its run's outcome and, for
an actor step, its changes' state) and its exit, when its run recorded one. An actor step's inputs SHALL be empty, and
its outputs SHALL be those its run recorded (spec: step-tools).

#### Scenario: An actor step read back
- **WHEN** the step `review` reads `.troupe/performance/1-write/step.json` after the step `write`, performed by writer,
  which declares no outputs, succeeded with changes and was approved
- **THEN** it reads step `write`, seq 1, kind `actor`, performer `writer`, empty inputs and outputs, outcome
  `succeeded`, changes `approved` and exit `done`

#### Scenario: A tool step read back
- **WHEN** the step `review` reads `.troupe/performance/2-pause/step.json` after `pause`, a wait of 0s
- **THEN** it reads step `pause`, seq 2, kind `tool`, tool `wait`, its input `for` and its outputs typed as its run
  recorded them, outcome `succeeded` and exit `done`

#### Scenario: A tool step's folder
- **WHEN** the step `review`, after the wait `pause`, lists `.troupe/performance/2-pause/`
- **THEN** it finds `brief.md`, `step.json`, `output.json` and `log.md`, and no `changes.diff`

### Requirement: A flow's next move is decided over its positions
What a step's end records with it, troupe's turn at the last gate, and whether the next step starts SHALL be decided by
the flow's decider, over the step the flow is at and the step its exit routes to. A later kind of flow SHALL add
places, phases and rows to that decider, not checks beside it. A step paused on a cue SHALL be one of its phases, and
resume one of its commands.

#### Scenario: A middle step troupe passes
- **WHEN** the step `write` ends with changes, its `next` is `review`, and troupe is its first approver
- **THEN** its end, its exit `done` and troupe's approval are recorded in one batch, and `review` starts on its work

#### Scenario: Ctrl-C between steps
- **WHEN** a person presses Ctrl-C after `write`'s end, before `review` starts
- **THEN** `review` doesn't start, and the performance ends `cancelled`

#### Scenario: perform leaving a flow with an error
- **WHEN** `review`'s worktree can't be made, and perform fails with that error
- **THEN** the error's fix also names `troupe accept <performance>` and `troupe discard <performance>`, which settle
  `write`'s work, once each

#### Scenario: A tool step's end lets the flow go on
- **WHEN** the wait `pause` ends and its `next` is `review`
- **THEN** `review` starts on the work so far, and no gate is recorded for the wait

### Requirement: Only a flow's actor steps are checked as actors
The rules for a step's performer (an actor that exists, and doesn't work in the theatre) SHALL apply to actor steps
alone. A tool step SHALL be checked against its tool's declaration instead (spec: tools).

#### Scenario: A flow of a wait alone
- **WHEN** a person sets a flow whose only step is `pause: {tool: wait, with: {for: 1h}}`
- **THEN** config holds the flow

### Requirement: An actor step can list the tools it's offered mid-step
A flow's actor step MAY have `tools`, a list checked as an actor's is. When it's present, the step's run SHALL be
offered exactly those tools, whatever its actor lists; when it's absent, the actor's list applies. A tool step SHALL
NOT take `tools`.

#### Scenario: A step that adds wait
- **WHEN** a flow's step `write` is `{performer: writer, tools: [wait]}` and `writer` lists no tools
- **THEN** `write`'s run is offered `wait`

#### Scenario: A step that takes the actor's tools away
- **WHEN** a flow's step `test` is `{performer: tester, tools: []}` and `tester` lists `[wait]`
- **THEN** `test`'s run is offered no pausing tool

#### Scenario: A tool step with tools
- **WHEN** a person sets a flow whose step is `{tool: wait, with: {for: 10m}, tools: [wait]}`
- **THEN** it is refused, saying a tool step takes no `tools`

## ADDED Requirements

### Requirement: A flow of several steps names its first with start
A flow with more than one step SHALL have `start`, the id of its first step. A flow of one step MAY leave it out, and
starts at its only step. A flow of several steps without `start` SHALL be refused, naming the flow, its steps and the
fix `troupe config set flows.<flow>.start <step>`. A `start` naming no step of the flow SHALL be refused as a `next`
naming none is.

#### Scenario: Two steps and no start
- **WHEN** a person sets the flow `post` with the steps `write` and `review` and no `start`
- **THEN** it is refused, naming `post`, `write` and `review`, with the fix `troupe config set flows.post.start
  <step>`, and nothing is recorded

#### Scenario: One step and no start
- **WHEN** a person sets the flow `tidy` whose only step is `tidy: {performer: tidier}`
- **THEN** config holds the flow, and performing it starts at `tidy`

#### Scenario: A start naming no step
- **WHEN** a person sets `flows.post.start` to `draft`, and `post` has no step `draft`
- **THEN** it is refused, naming `flows.post.start`, `draft` and the steps it has

### Requirement: A step's next names the step its done exit goes on to
A step's `next` SHALL be the id of one step of the same flow, the step that runs after it when it exits `done`. A step
with no `next` SHALL end the flow when it exits `done`, and the work lands at its gate as the flow's last actor step's
does. A `next` naming no step of the flow SHALL be refused, naming the flow, the step and the edge.

#### Scenario: A next naming no step
- **WHEN** a person sets `flows.post.steps.write.next` to `reveiw`, and `post` has no step `reveiw`
- **THEN** it is refused, naming `flows.post.steps.write.next`, the edge `write → reveiw`, and the steps it has

#### Scenario: A list in next
- **WHEN** a person sets `flows.post.steps.write.next` to `[review, test]`
- **THEN** it is refused, saying `next` names one step

### Requirement: Every step is reached from start, and no step reaches itself
Every step of a flow SHALL be reached from `start` by following `next`. A step nothing reaches, and a cycle of `next`,
SHALL each be refused when the flow is set, merged or swept, naming the flow, the steps and the edges. A merge whose
sides each keep the flow whole but together leave either SHALL be a conflict.

#### Scenario: A step nothing reaches
- **WHEN** a person sets the flow `post` with `start: write`, `write: {performer: writer}` and `review: {performer:
  reviewer}`
- **THEN** it is refused, naming the step `review` and that nothing reaches it from `start: write`

#### Scenario: A cycle
- **WHEN** a person sets the flow `post` whose `write` goes on to `review` and `review` goes on to `write`
- **THEN** it is refused, naming the cycle `write → review → write`, and nothing is recorded

#### Scenario: A merge that leaves a step unreached
- **WHEN** one side of a merge removes `write`'s `next`, and the other adds the step `review` that only `write`'s
  `next` reached
- **THEN** the merge is a conflict at `flows.post.steps.write.next`, which both sides changed, and taking the side
  that removed it leaves a flow refused for the step `review` that nothing reaches

### Requirement: The list form and a step's approvers, id and actor are refused
A flow's `steps` given as a list SHALL be refused, with a fix that shows the same steps as a map with `start` and
`next`. A step's `approvers`, `id` or `actor` SHALL be refused, each naming the step and the field: `approvers`
saying the step's gate tries its actor's approvers, `id` that the step's key is its id, and `actor` that a step names
its `performer`.

#### Scenario: A list of steps
- **WHEN** a person writes `steps: [{actor: writer}, {actor: reviewer}]` into `.troupe/flows/post.yaml` and runs a
  command that sweeps
- **THEN** it is refused, naming `flows.post.steps`, with a fix that shows `start: writer` and the steps `writer`
  (performer writer, next reviewer) and `reviewer` (performer reviewer), and config keeps the flow as it was

#### Scenario: A step's approvers
- **WHEN** a person sets `flows.post.steps.review.approvers` to `[director]`
- **THEN** it is refused, naming the step `review` and saying its gate tries its actor's approvers, set with `troupe
  config set actors.<actor>.approvers`

#### Scenario: A step written with actor
- **WHEN** a person sets the step `write` to `{actor: writer}`
- **THEN** it is refused, naming `flows.post.steps.write.actor` and saying a step names its `performer`

### Requirement: A step's id is never one troupe reserves
A step's id SHALL NOT be a name troupe reserves (spec: config, its reserved names). A step with one SHALL be refused,
naming the step and why the name is reserved.

#### Scenario: A reserved step id
- **WHEN** a person sets a flow whose step's id is a reserved name
- **THEN** it is refused, naming the step and the reason troupe reserves it, and nothing is recorded

### Requirement: An actor step's timeout is its run's timeout
An actor step MAY have `timeout`, a duration longer than zero, which its run is held to in place of its actor's and the
theatre's run timeout; `troupe perform --timeout` SHALL still win over it. A step's `runs.timeout` SHALL be refused,
with the fix that sets the step's `timeout`.

#### Scenario: A step's timeout
- **WHEN** a flow's step `write` has `timeout: 20m`, its actor's `runs.timeout` is `1h`, and the flow is performed
  without `--timeout`
- **THEN** `write`'s run is held to 20 minutes, and its start records the limit as coming from the step

#### Scenario: A step's runs.timeout
- **WHEN** a person sets `flows.post.steps.write.runs.timeout` to `30m`
- **THEN** it is refused, with the fix `troupe config set flows.post.steps.write.timeout 30m`

### Requirement: Every step's run records the exit it took
A step's run that ends on its own SHALL record `Run.Exited` in the same batch as its end: `done` when it succeeded,
`failed` with its reason when it failed, crashed or couldn't start, and `timeout` when it timed out. A cancelled run
SHALL record no exit. An exit other than `done` SHALL end the performance `failed`, its work held, as a failed step
does.

#### Scenario: A step that succeeds
- **WHEN** the step `write` ends `succeeded`
- **THEN** its run records `Run.Exited` with exit `done`, in the batch of its end

#### Scenario: A step that times out
- **WHEN** the step `write` has `timeout: 1m` and its run goes on longer
- **THEN** its run ends `timed-out`, records exit `timeout`, the next step doesn't start, and the performance ends
  `failed` with `write`'s work held

#### Scenario: A step that fails
- **WHEN** the step `write`'s runner reports a failure
- **THEN** its run records exit `failed` with the failure's reason, and the performance ends `failed`

#### Scenario: A cancelled step
- **WHEN** a person presses Ctrl-C while the step `write` runs
- **THEN** its run ends `cancelled` and records no exit

## REMOVED Requirements

### Requirement: A step's approvers come from the step, its actor, or the default
**Reason**: A step no longer has approvers (decided on #881, 2026-12-22); its gate, until S5 removes gates, tries its
actor's approvers, else troupe then director, as a single run's does.
**Migration**: Set the approvers on the actor (`troupe config set actors.<actor>.approvers ...`); a step that sets
`approvers` is refused with that fix.
