# flows Specification

## Purpose

Capability: `cap:flows`, `cap:config`, `cap:performance`

Defines a flow in config, an ordered list of steps that each name an actor, and performs it as one performance whose
steps run in sequence, each building on the work before it, unattended unless a gate stops it.

## Requirements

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

### Requirement: A flow's steps must be performable
Config SHALL refuse a flow with no steps, a step naming an actor config doesn't have, and a step whose actor works in
the theatre, naming the flow, the step and the rule. Removing an actor a flow names, or setting it to work in the
theatre, SHALL be refused the same way. A merge that leaves any of these SHALL be a conflict. The same actor MAY appear
in more than one step.

#### Scenario: An actor that doesn't exist
- **WHEN** a person sets a flow whose step names `nobody`
- **THEN** it is refused, naming the flow, the step and that no actor `nobody` exists, and nothing is recorded

#### Scenario: Removing an actor a flow uses
- **WHEN** a person runs `troupe config unset actors.writer` while the flow `review` names it
- **THEN** it is refused, naming `review`, and nothing is recorded

#### Scenario: A step working in the theatre
- **WHEN** a person sets a flow whose step names an actor with `workspace: theatre`
- **THEN** it is refused, naming the step and the actor's workspace

#### Scenario: The same actor twice
- **WHEN** a person sets a flow whose steps are writer, reviewer, writer
- **THEN** config holds the flow

### Requirement: Flows and actors share one namespace
A flow SHALL NOT have the name of an actor. Setting either with the other's name SHALL be refused, naming both, and a
merge that leaves both SHALL be a conflict.

#### Scenario: A flow named like an actor
- **WHEN** config has the actor `review` and a person sets the flow `review`
- **THEN** it is refused, naming the actor `review`, and nothing is recorded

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

### Requirement: Each step works on the steps before it
Each step SHALL work in its own worktree, made at the performance's base commit with the performance's changes so far
applied to it, all or nothing. A step's diff SHALL hold only what that step changed, and its audit SHALL judge only
those changes. The person's files SHALL NOT change until the last step's gate.

#### Scenario: The second step sees the first's work
- **WHEN** step 1 writes `src/a.txt` and step 2's runner reads it
- **THEN** step 2 reads step 1's content, and step 2's diff doesn't hold step 1's change

#### Scenario: Nothing reaches the person's files mid-flow
- **WHEN** a flow's first step has run and its second is running
- **THEN** the theatre's own files are as they were before the perform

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

### Requirement: A step's approvers come from the step, its actor, or the default
A step's gate SHALL try the step's own approvers when it sets them, else its actor's, else `[troupe, director]`. The
performance's start and the step's run start SHALL record them with where they came from: `step`, `actor` or
`default`.

#### Scenario: Approvers set on the step
- **WHEN** a flow's step sets `approvers: [director]` and its actor sets none
- **THEN** the step's run start records `director` from `step`

### Requirement: Before the last step, approving lets the work go on
At every step before the last with changes, approving SHALL record `Run.ChangesApproved` on the step's run, carrying
the approval, and the next step SHALL start. troupe SHALL approve such a gate when the step's changes apply to the
performance's work so far. A step that changes nothing SHALL reach no gate, and the next step SHALL start. The last
step here is the flow's last actor step: a tool step has no gate.

#### Scenario: troupe lets a step through
- **WHEN** step 1 of 2 succeeds with changes and its approvers are the default
- **THEN** step 1's run records `Run.ChangesApproved` with troupe's approval in role `troupe`, and step 2 starts

#### Scenario: A person first, mid-flow
- **WHEN** step 1 of 2 succeeds with changes and its approvers are `[director]`
- **THEN** a cue is raised for `director`, step 2 doesn't start, `perform` exits 4, and the performance has no end

#### Scenario: A gate before a tool step
- **WHEN** step 1 of writer, wait 10m, reviewer succeeds with changes and its approvers are `[director]`
- **THEN** a cue is raised for `director` at writer's end, and the wait doesn't start until it's approved

### Requirement: The last step's gate lands the whole flow
The flow's last actor step's gate SHALL be passed whenever the performance has changes, even if that step had none.
Keeping the work SHALL apply the performance's whole diff to the person's files, all or nothing, recorded as
`Run.ChangesAccepted` on that step's run, and a conflict SHALL pass to `director` as a single run's gate does. When
tool steps follow it, the work SHALL be kept when the flow ends.

#### Scenario: A flow landing
- **WHEN** writer and reviewer both change files and troupe keeps the work at reviewer's gate
- **THEN** the theatre's files hold both steps' changes, and the performance ends `completed`

#### Scenario: A last step with no changes
- **WHEN** writer changes `src/a.txt` and the last step, tester, changes nothing
- **THEN** tester's gate is passed with the performance's diff, and `src/a.txt` lands

#### Scenario: A landing after a wait
- **WHEN** writer changes `src/a.txt` in the flow writer, wait 1h, and the wait is resumed once due
- **THEN** `src/a.txt` lands when the wait ends, recorded as `Run.ChangesAccepted` on writer's run

### Requirement: Approving a waiting step carries the flow on
`troupe approve` on a step waiting before the last SHALL record its approval and run the remaining steps in the
foreground, sending perform's updates and exiting as `perform` does. The remaining steps SHALL use config as it was at
the performance's start. `--rehearse` SHALL check the remaining steps and run nothing.

#### Scenario: Carrying on after an approval
- **WHEN** a flow waits after step 1 of 2, and a person runs `troupe approve <performance> --reason "looks right"`
- **THEN** step 2 runs, its gate lands the work, and approve exits 0

#### Scenario: Config edited while the flow waits
- **WHEN** a person changes step 2's actor's options while the flow waits after step 1, then approves
- **THEN** step 2 runs with the options the actor had when the performance started

### Requirement: A stopped flow stops whole
Rejecting a step SHALL end the performance `rejected` and remove every worktree it made. A step that doesn't succeed
SHALL end it `failed` (`cancelled` for Ctrl-C), with nothing after it run, and its work so far SHALL be accepted or
discarded only as a whole, through the performance: naming one of its runs SHALL be refused with
`performance.settled-whole`, whose fix names what the flow's state allows. A waiting performance SHALL NOT time out.

#### Scenario: A failed second step
- **WHEN** step 2 of 3 fails after step 1 changed files
- **THEN** step 3 doesn't run, the performance ends `failed`, and `troupe accept <performance>` applies steps 1 and 2's
  changes together

#### Scenario: Naming one of a failed flow's runs
- **WHEN** a person runs `troupe accept` with step 1's run id from a failed two-step performance
- **THEN** it is refused with `performance.settled-whole`, naming the performance

### Requirement: A stopped flow is settled from the run that holds its work
`accept <performance>`, `discard <performance>` and `diff <performance>` SHALL act on the run holding the flow's work
so far: walking back from the latest past runs that couldn't start, stopped with no end, or succeeded holding no work,
never past a step that undid it. A step found that let its work go on SHALL be settled whole, with every run walked
past discarded in the same batch. While anything holds the flow, all three SHALL be refused with
`performance.running`.

#### Scenario: A step that couldn't start
- **WHEN** step 2's worktree can't be built on step 1's work, and a person runs `troupe accept <performance>`
- **THEN** step 1's work is applied, step 2's run is discarded, and the flow's worktrees are gone

#### Scenario: A step that changed nothing before one that couldn't start
- **WHEN** step 1 changes files, step 2 changes nothing, step 3 can't start, and a person runs `troupe accept
  <performance>`
- **THEN** step 1's work is applied, and steps 2 and 3 are discarded

#### Scenario: A step that undid the work before one that couldn't start
- **WHEN** step 2 undoes step 1's changes, step 3 can't start, and a person runs `troupe accept <performance>`
- **THEN** it is refused with `run.no-changes`, and step 1's work isn't applied

#### Scenario: Between two steps
- **WHEN** a person runs `troupe discard <performance>` while perform is between step 1's end and step 2's start
- **THEN** it is refused with `performance.running`, and the flow carries on

### Requirement: A flow's commands are decided by its decider
approve, reject, accept, discard and diff on a flow, naming it or any of its runs, SHALL be decided from its recorded
events and its runs': where it is, the run holding its work so far, and what that run holds. Each refusal's fix SHALL
name only commands that state allows: the performance, not a run, and only discard when there's nothing to keep.

#### Scenario: A failed step holding the work
- **WHEN** step 2 of 3 fails after writing, and a person runs `troupe approve <performance>`
- **THEN** it is refused with `gate.no-cue`, whose fix names `troupe accept <performance>` and `troupe discard
  <performance>`, not step 2's run

#### Scenario: A step that undid the work, then one that couldn't start
- **WHEN** step 2 undoes step 1's work, step 3 can't start, and a person runs `troupe approve <performance>`
- **THEN** it is refused, and its fix names only `troupe discard <performance>`

#### Scenario: A step taken on by the next
- **WHEN** step 2 waits at its gate, and a person runs `troupe approve` naming step 1's run
- **THEN** it is refused, and its fix names `troupe approve <performance>` and `troupe reject <performance>`

#### Scenario: Answering a flow that's being carried on
- **WHEN** this clone carries a flow on, and a person runs `troupe reject` naming any of its runs
- **THEN** it is refused with `performance.running`, whose fix names `troupe logs <performance> --follow`

#### Scenario: Following a refusal's fix
- **WHEN** any command on a flow is refused, and the person runs a command its fix names
- **THEN** that command succeeds, unless the first refusal said to wait while something holds the flow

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

### Requirement: Only a flow's actor steps are checked as actors
The rules for a step's actor (it exists, and it doesn't work in the theatre) SHALL apply to actor steps alone. A tool
step SHALL be checked against its tool's declaration instead (spec: tools).

#### Scenario: A flow of a wait alone
- **WHEN** a person sets a flow whose only step is `{tool: wait, with: {for: 1h}}`
- **THEN** config holds the flow

### Requirement: A tool step passes the work before it on
A tool step SHALL change no files and SHALL reach no gate. The step after it SHALL be built on the performance's work
so far, as it was before the tool step, and the work SHALL be held by the step that last had it.

#### Scenario: Building on the work across a wait
- **WHEN** writer changes `src/a.txt`, a wait ends, and reviewer starts
- **THEN** reviewer's worktree holds writer's change to `src/a.txt`

### Requirement: A step's gate is part of the step
Every step's gate, its approvers and any cue they raise, SHALL happen at the step's end, before the next step starts,
whether the next step is an actor's or a tool's.

#### Scenario: Approving before a wait starts
- **WHEN** writer's approvers are `[director]` in the flow writer, wait-until Monday 09:00, performed on Friday
- **THEN** director's cue is raised on Friday at writer's end, and the wait starts only once it's approved

### Requirement: Approving the last actor step before tool steps keeps its work at the end
When tool steps follow the flow's last actor step, approving its gate SHALL record `Run.ChangesApproved` marked as
kept at the end, carrying the approval, and the tool steps SHALL start. The person's files SHALL NOT change until the
flow's last step ends; then troupe SHALL apply the work as the landing, without asking again.

#### Scenario: troupe's check before a wait
- **WHEN** writer, the last actor step before a wait, ends with changes that apply cleanly, with the default approvers
- **THEN** writer's run records `Run.ChangesApproved` kept at the end, by troupe, the wait pauses, and the files are
  unchanged

#### Scenario: A person approves on Friday
- **WHEN** director approves writer's cue on Friday before a wait until Monday, and the wait is resumed on Monday
- **THEN** writer's work lands on Monday without a second cue, and the performance ends `completed`

### Requirement: The landing checks the work again at the flow's end
At the flow's end, troupe SHALL check the work still applies to the person's files. If it doesn't, the gate SHALL pass
to `director`, recorded with its files on the landing step's run, with a cue there: approving keeps it as a conflict's
pass does today, and rejecting ends the performance `rejected` with nothing landed.

#### Scenario: Main moved over the weekend
- **WHEN** writer's work was approved on Friday, the person's files changed `src/a.txt` since, and the wait ends on
  Monday
- **THEN** the gate passes to `director` naming `src/a.txt`, a cue is raised on writer's run, and resume exits 4

#### Scenario: Waiting at the landing
- **WHEN** a flow waits at its landing's cue and a person runs `troupe approve <performance>`
- **THEN** the work is kept and the performance ends `completed`

### Requirement: A run approved to keep at the end is settled at the landing
A run whose changes were approved to be kept at the flow's end SHALL NOT be settled by that approval: it SHALL then
record its landing, an acceptance, or a pass and cue followed by an acceptance or a rejection, or a discard of the
performance's work. A run approved to go on SHALL stay as settled as today.

#### Scenario: A pass after an approval to keep at the end
- **WHEN** writer's run was approved to keep at the end, and the work conflicts at the landing
- **THEN** writer's run records the gate's pass to `director` and a cue, after its approval

#### Scenario: A pass after an approval to go on
- **WHEN** troupe would record a pass on a run approved to go on to the next step
- **THEN** it is refused with `run.out-of-sequence`

### Requirement: A step is told the performance's inputs
When a performance has inputs, every step's direction SHALL hold them, one line each with the input's name and its
value, after the performance's direction and before the step's own direction.

#### Scenario: A first step told the inputs
- **WHEN** the flow `release` declares `pr`, a number, its first step is writer, and a person performs it with
  `--input pr=12`
- **THEN** writer's direction holds a line naming `pr` and 12

#### Scenario: A flow with no inputs
- **WHEN** a flow that declares no inputs is performed
- **THEN** its steps' directions hold no line of inputs

### Requirement: Every earlier step reads back the same way, whatever its kind
Each earlier step's history folder SHALL also hold `step.json`: its step number, its id when it has one, its kind
(`actor` or `tool`), its actor's or tool's name, its inputs and outputs as typed values as recorded, and its status:
its run's outcome and, for an actor step, its changes' state. An actor step's inputs SHALL be empty, and its outputs
SHALL be those its run recorded (spec: step-tools).

#### Scenario: An actor step read back
- **WHEN** reviewer, step 2, reads `.troupe/performance/1-writer/step.json` after writer, which declares no outputs,
  succeeded with changes and was approved
- **THEN** it reads step 1, kind `actor`, actor `writer`, empty inputs and outputs, outcome `succeeded` and changes
  `approved`

#### Scenario: A tool step read back
- **WHEN** reviewer, step 3, reads `.troupe/performance/2-wait/step.json` after a wait of 0s whose id is `pause`
- **THEN** it reads step 2, id `pause`, kind `tool`, tool `wait`, its input `for` and its outputs typed as its run
  recorded them, and outcome `succeeded`

#### Scenario: A tool step's folder
- **WHEN** reviewer, step 3 after a wait, lists `.troupe/performance/2-wait/`
- **THEN** it finds `brief.md`, `step.json`, `output.json` and `log.md`, and no `changes.diff`

### Requirement: The performance's inputs are readable in each step's worktree
When a performance has inputs, every step's worktree, the first's included, SHALL hold
`.troupe/performance/inputs.json`, the inputs as typed values as the performance's start recorded them. No tool SHALL
change it, and it SHALL NOT be part of any diff.

#### Scenario: Reading the performance's inputs
- **WHEN** the flow `release` was performed with `--input pr=12` and its first step, writer, reads
  `.troupe/performance/inputs.json`
- **THEN** it reads `pr` as the number 12, typed as recorded

#### Scenario: No inputs, no file
- **WHEN** a flow that declares no inputs is performed
- **THEN** no step's worktree holds `.troupe/performance/inputs.json`

### Requirement: An actor step with outputs reads back its outputs
An earlier actor step whose actor declares outputs SHALL read back with them: its `step.json`'s outputs hold what its
run recorded, and its folder holds `output.json`, those outputs as typed values.

#### Scenario: Writer's PR read back
- **WHEN** reviewer, step 2, reads `.troupe/performance/1-writer/` after writer set `pr` to 12 and succeeded
- **THEN** `step.json`'s outputs and `output.json` both hold `pr` as `{"type": "number", "value": 12}`

### Requirement: An actor step can list the tools it's offered mid-step
A flow's actor step MAY have `tools`, a list checked as an actor's is. When it's present, the step's run SHALL be
offered exactly those tools, whatever its actor lists; when it's absent, the actor's list applies. A tool step SHALL
NOT take `tools`.

#### Scenario: A step that adds wait
- **WHEN** a flow's step 1 is `{actor: writer, tools: [wait]}` and `writer` lists no tools
- **THEN** step 1's run is offered `wait`

#### Scenario: A step that takes the actor's tools away
- **WHEN** a flow's step 1 is `{actor: tester, tools: []}` and `tester` lists `[wait]`
- **THEN** step 1's run is offered no pausing tool

#### Scenario: A tool step with tools
- **WHEN** a person sets a flow whose step is `{tool: wait, with: {for: 10m}, tools: [wait]}`
- **THEN** it is refused, saying a tool step takes no `tools`

### Requirement: Flow steps use every tool, whatever an actor lists
A flow's tool steps SHALL be allowed whatever tools any actor lists.

#### Scenario: A wait step between actors that list nothing
- **WHEN** a flow is writer, `wait 10m`, reviewer, and neither actor lists any tool
- **THEN** the flow is set, and its wait step pauses it as any wait step does
