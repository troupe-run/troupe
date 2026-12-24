# flows Specification

## Purpose

Capability: `cap:flows`, `cap:config`, `cap:performance`

Defines a flow in config, an ordered list of steps that each name an actor, and performs it as one performance whose
steps run in sequence, each building on the work before it, unattended unless a gate stops it.

## Requirements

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
- **THEN** it is refused, naming the step and saying a step has no approvers: an approval is a step whose exits are
  its outcomes

#### Scenario: A tool step set by command
- **WHEN** a person runs `troupe config set 'flows.review.steps.pause={"tool": "wait", "with": {"for": "10m"},
  "next": "review"}'` and `troupe config set flows.review.steps.write.next pause`
- **THEN** config holds the flow `review` with the tool step `pause` between `write` and `review`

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

### Requirement: Performing a flow runs its steps in order
`troupe perform <name>` SHALL perform the flow when `<name>` is a flow, recording one performance and running its
steps from `start` as runs, one after another, each the step the exit before it routes to, until an exit reaches an
end, a step pauses, or a landing conflicts. A rehearsal SHALL check every step, show `start` and each step as its run
would start, with its performer or tool and each exit's route, the built-in ends included, and run nothing; one
refusal refuses the whole flow.

#### Scenario: A flow that runs to the end
- **WHEN** a person performs the flow `review` (`write`, then `review`), each run succeeds, and the work applies
  cleanly at the landing
- **THEN** one performance is recorded, writer's run is the step `write` and reviewer's is the step `review`, each
  exits `done`, and the performance ends `completed`

#### Scenario: A rehearsal shows every step
- **WHEN** a person rehearses the flow `review` (`write` by writer, then `review` by reviewer)
- **THEN** it shows `start: write`, and both steps, each with its performer, runner, effects and workspace and no
  approvers, `write`'s exits `done → review`, `failed → ends failed` and `timeout → ends timed-out`, and `review`'s
  `done → land`, and nothing is recorded

#### Scenario: A rehearsal shows every exit
- **WHEN** a person rehearses the flow `post` with `write: {performer: writer, next: review}` and `review: {performer:
  editor, next: {approve: land, amend: rewrite, reject: discard}}`, and `rewrite: {performer: writer}`
- **THEN** it shows `start: write`, `write`'s exits `done → review`, `failed → ends failed` and `timeout → ends
  timed-out`, `review`'s `approve → land`, `amend → rewrite`, `reject → discard`, `failed → ends failed` and `timeout
  → ends timed-out`, and `rewrite`'s `done → land`, and nothing is recorded

#### Scenario: A rehearsal with one refused step
- **WHEN** a person rehearses a flow whose second step's runtime has no credential
- **THEN** it is refused with that step's error, and no performance or run is recorded

#### Scenario: A flow that pauses
- **WHEN** a person performs the flow `write`, then `pause` (wait 10m), then `review`, and writer succeeds
- **THEN** `pause`'s run pauses, reviewer doesn't start, and the performance has no end

#### Scenario: A flow of tools alone
- **WHEN** a person performs a flow whose only step is `pause`, a wait of 0s
- **THEN** the wait ends at once, and the performance ends `completed` with nothing to keep

#### Scenario: A branch not taken
- **WHEN** `review` in the flow `post` exits `approve`, routed to `land`
- **THEN** `rewrite` doesn't run, and troupe's landing check lands the work

### Requirement: Perform names each step as it starts
For a flow, `perform` SHALL send the performance's start once, naming the flow and its number of steps, then each
step's run id, step id and visit as the step starts. The CLI SHALL write `troupe: performance <id> (<flow>, <n> steps)
starting`, then `troupe: step <step id>: run <id> starting` for a step's first visit, and `troupe: step <step id>
(visit <n>): run <id> starting` from its second, with no step number, and `(<agent>, as <role>)` after `starting` for a
role's step. A one-actor perform's line SHALL name no step.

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

#### Scenario: Progress round a loop
- **WHEN** a person performs the flow `post` (`write`, then `review`, whose `amend` routes to `write`), and `review`'s
  agent chooses `amend` once
- **THEN** standard error names `step write`, `step review`, `step write (visit 2)`, then `step review (visit 2)`,
  each with its run id

#### Scenario: One actor
- **WHEN** a person runs `troupe perform writer`
- **THEN** standard error's run line names no step

### Requirement: Each step works on the steps before it
Each step SHALL work in its own worktree, made at the performance's base commit with the performance's changes so far
applied to it, all or nothing. A step's diff SHALL hold only what that step changed, and its audit SHALL judge only
those changes. The person's files SHALL NOT change until the flow lands (spec: landing-check).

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

### Requirement: A stopped flow stops whole
Discarding a flow's work before it ends SHALL end the performance `rejected` and remove its worktrees. An unrouted
`failed` or `timeout` exit, or one routed to `stop`, SHALL end it with nothing after it run (`cancelled` for Ctrl-C),
its work settled only whole, through the performance: naming one of its runs SHALL be refused with
`performance.settled-whole`. A waiting performance SHALL NOT time out.

#### Scenario: A failed second step
- **WHEN** step `review` fails after step `write` changed files, and `review` routes no `failed`
- **THEN** nothing after it runs, the performance ends `failed`, and `troupe accept <performance>` applies `write`'s
  and `review`'s changes together

#### Scenario: A step that stops
- **WHEN** `review`'s run exits `hold`, routed to `stop`
- **THEN** nothing after it runs, the performance ends `stopped` with its work held, and `troupe accept
  <performance>` or `troupe discard <performance>` settles it

#### Scenario: Naming one of a failed flow's runs
- **WHEN** a person runs `troupe accept` with step 1's run id from a failed two-step performance
- **THEN** it is refused with `performance.settled-whole`, naming the performance

#### Scenario: Discarding a flow's work
- **WHEN** step 1 of 2 changed files, step 2 failed, and a person runs `troupe discard <performance>`
- **THEN** both steps' worktrees are gone, the person's files are unchanged, and the performance's outcome stays
  `failed`

### Requirement: A stopped flow is settled from the run that holds its work
`accept <performance>`, `discard <performance>` and `diff <performance>` SHALL act on the run holding the flow's work
so far: walking back from the latest past runs that couldn't start, stopped with no end, or succeeded holding no work,
never past a step that undid it. A step found whose work went on SHALL be settled whole, with every run walked past
discarded in the same batch. While anything holds the flow, all three SHALL be refused with `performance.running`.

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

#### Scenario: Ctrl-C after a step's work went on
- **WHEN** step 1 exited `done` to step 2, a person pressed Ctrl-C before step 2 started, and then runs `troupe
  accept <performance>`
- **THEN** step 1's work is applied, and the flow's worktrees are gone

### Requirement: A flow's commands are decided by its decider
accept, discard and diff on a flow, naming it or any of its runs, SHALL be decided from its recorded events and its
runs': where it is, the run holding its work so far, and what that run holds. Each refusal's fix SHALL name only
commands that state allows: the performance, not a run, and only discard when there's nothing to keep.

#### Scenario: A failed step holding the work
- **WHEN** step 2 of 3 fails after writing, and a person runs `troupe accept` naming step 2's run
- **THEN** it is refused with `performance.settled-whole`, whose fix names `troupe accept <performance>` and `troupe
  discard <performance>`, not step 2's run

#### Scenario: A step that undid the work, then one that couldn't start
- **WHEN** step 2 undoes step 1's work, step 3 can't start, and a person runs `troupe accept <performance>`
- **THEN** it is refused, and its fix names only `troupe discard <performance>`

#### Scenario: A step taken on by the next
- **WHEN** step 1's work went on to step 2, step 2's landing conflicted, and a person runs `troupe accept` naming
  step 1's run
- **THEN** it is refused, and its fix names `troupe accept <performance>` and `troupe discard <performance>`

#### Scenario: Answering a flow that's being carried on
- **WHEN** this clone carries a flow on, and a person runs `troupe discard` naming any of its runs
- **THEN** it is refused with `performance.running`, whose fix names `troupe logs <performance> --follow`

#### Scenario: Following a refusal's fix
- **WHEN** any command on a flow is refused, and the person runs a command its fix names
- **THEN** that command succeeds, unless the first refusal said to wait while something holds the flow

### Requirement: Only a flow's actor steps are checked as actors
The rules for a step's performer (an actor that exists, and doesn't work in the theatre) SHALL apply to actor steps
alone. A tool step SHALL be checked against its tool's declaration instead (spec: tools).

#### Scenario: A flow of a wait alone
- **WHEN** a person sets a flow whose only step is `pause: {tool: wait, with: {for: 1h}}`
- **THEN** config holds the flow

### Requirement: A tool step passes the work before it on
A tool step SHALL change no files. The step after it SHALL be built on the performance's work so far, as it was before
the tool step, and the work SHALL be held by the step that last had it.

#### Scenario: Building on the work across a wait
- **WHEN** writer changes `src/a.txt`, a wait ends, and reviewer starts
- **THEN** reviewer's worktree holds writer's change to `src/a.txt`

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
Each earlier step's history folder SHALL also hold `step.json`: its step id, its `seq`, its kind (`actor` or `tool`),
its performer or its tool, its inputs and outputs as typed values as recorded, its status (its run's outcome and, for
an actor step, its changes' state) and its exit, when its run recorded one. An actor step's inputs SHALL be empty, and
its outputs SHALL be those its run recorded (spec: step-tools).

#### Scenario: An actor step read back
- **WHEN** the step `review` reads `.troupe/performance/1-write/step.json` after the step `write`, performed by writer,
  which declares no outputs, succeeded with changes whose work went on to `review`
- **THEN** it reads step `write`, seq 1, kind `actor`, performer `writer`, empty inputs and outputs, outcome
  `succeeded`, changes `went-on` and exit `done`

#### Scenario: A tool step read back
- **WHEN** the step `review` reads `.troupe/performance/2-pause/step.json` after `pause`, a wait of 0s
- **THEN** it reads step `pause`, seq 2, kind `tool`, tool `wait`, its input `for` and its outputs typed as its run
  recorded them, outcome `succeeded` and exit `done`

#### Scenario: A tool step's folder
- **WHEN** the step `review`, after the wait `pause`, lists `.troupe/performance/2-pause/`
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
- **WHEN** a flow's step `write` is `{performer: writer, tools: [wait]}` and `writer` lists no tools
- **THEN** `write`'s run is offered `wait`

#### Scenario: A step that takes the actor's tools away
- **WHEN** a flow's step `test` is `{performer: tester, tools: []}` and `tester` lists `[wait]`
- **THEN** `test`'s run is offered no pausing tool

#### Scenario: A tool step with tools
- **WHEN** a person sets a flow whose step is `{tool: wait, with: {for: 10m}, tools: [wait]}`
- **THEN** it is refused, saying a tool step takes no `tools`

### Requirement: Flow steps use every tool, whatever an actor lists
A flow's tool steps SHALL be allowed whatever tools any actor lists.

#### Scenario: A wait step between actors that list nothing
- **WHEN** a flow is writer, `wait 10m`, reviewer, and neither actor lists any tool
- **THEN** the flow is set, and its wait step pauses it as any wait step does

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
A step's `next` SHALL be one step id or built-in end, its single exit `done` routed there, or a map from exit names
to routes, each exactly one step of the same flow or one of `land`, `discard` and `stop`. A list, an empty route, or
a route naming nothing SHALL be refused, naming the flow, the step and the exit. A step with no `next`, or whose map
routes only `failed` and `timeout`, SHALL have the single exit `done`, which lands the work by the landing check
(spec: landing-check).

#### Scenario: A next naming no step
- **WHEN** a person sets `flows.post.steps.write.next` to `reveiw`, and `post` has no step `reveiw`
- **THEN** it is refused, naming `flows.post.steps.write.next`, the edge `write → reveiw`, and the steps it has

#### Scenario: A list in next
- **WHEN** a person sets `flows.post.steps.write.next` to `[review, test]`
- **THEN** it is refused, saying an exit names one step or end

#### Scenario: Named exits
- **WHEN** a person sets `flows.post.steps.review.next` to `{approve: land, amend: rewrite, reject: discard}`
- **THEN** config holds it, and `review`'s exits are `approve`, `amend`, `reject`, `failed` and `timeout`

#### Scenario: An exit routed to nothing
- **WHEN** a person sets `flows.post.steps.review.next.approve` to an empty value
- **THEN** it is refused, naming `flows.post.steps.review.next.approve`, with the fix naming `land`, `discard`, `stop`
  and the flow's steps

#### Scenario: Only failed routed
- **WHEN** the step `write` has `next: {failed: fix}`, and its run succeeds
- **THEN** it exits `done`, and troupe's landing check lands the work

### Requirement: Every step is reached from start, and every loop has a way out
Every step of a flow SHALL be reached from `start` by following its exits' routes; a cycle through any exits SHALL be
allowed, as a loop. A step nothing reaches, and a loop that no exit but `failed` and `timeout` leaves for a step
outside it or an end, SHALL each be refused when the flow is set, merged or swept, naming the flow, the steps and the
loop's edges, each with its exit when it isn't `done`. A merge whose sides together leave either SHALL be a conflict.

#### Scenario: A step nothing reaches
- **WHEN** a person sets the flow `post` with `start: write`, `write: {performer: writer}` and `review: {performer:
  reviewer}`
- **THEN** it is refused, naming the step `review` and that nothing reaches it from `start: write`

#### Scenario: A cycle
- **WHEN** a person sets the flow `post` whose `write` goes on to `review`, and `review`'s `approve` lands and its
  `amend` goes on to `write`
- **THEN** config holds the flow

#### Scenario: A loop with no way out
- **WHEN** a person sets the flow `post` whose `write` goes on to `review`, and `review: {performer: editor, next:
  write}`
- **THEN** it is refused, naming the steps `write` and `review`, the loop `write → review → write`, and the fix: route
  one of their exits, other than `failed` and `timeout`, to a step outside the loop or to an end
- **AND** nothing is recorded

#### Scenario: A loop left only by failing
- **WHEN** `review: {performer: editor, next: {amend: write, failed: discard}}` and `write` goes on to `review`
- **THEN** it is refused as a loop with no way out: `failed` isn't a way out

#### Scenario: A step reached only on a branch
- **WHEN** `review`'s `amend` exit is the only route to `rewrite`
- **THEN** config holds the flow: `rewrite` is reached from `start`

#### Scenario: A merge that leaves a step unreached
- **WHEN** one side of a merge removes `write`'s `next`, and the other adds the step `review` that only `write`'s
  `next` reached
- **THEN** the merge is a conflict at `flows.post.steps.write.next`, which both sides changed, and taking the side
  that removed it leaves a flow refused for the step `review` that nothing reaches

### Requirement: The list form and a step's approvers, id and actor are refused
A flow's `steps` given as a list SHALL be refused, with a fix that shows the same steps as a map with `start` and
`next`. A step's `approvers`, `id` or `actor` SHALL be refused, each naming the step and the field: `approvers`
saying a step has no approvers, since an approval is a step whose exits are its outcomes, `id` that the step's key is
its id, and `actor` that a step names its `performer`.

#### Scenario: A list of steps
- **WHEN** a person writes `steps: [{actor: writer}, {actor: reviewer}]` into `.troupe/flows/post.yaml` and runs a
  command that sweeps
- **THEN** it is refused, naming `flows.post.steps`, with a fix that shows `start: writer` and the steps `writer`
  (performer writer, next reviewer) and `reviewer` (performer reviewer), and config keeps the flow as it was

#### Scenario: A step's approvers
- **WHEN** a person sets `flows.post.steps.review.approvers` to `[director]`
- **THEN** it is refused, naming the step `review` and saying a step has no approvers: an approval is a step whose
  exits are its outcomes, such as an `ask` step whose choices route to `land` and `discard`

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
A step's run that ends on its own SHALL record `Run.Exited` in its end's batch, with the exit and its reason: on
success, the exit its agent chose with Finish, or its step's single exit; `failed` when it failed, crashed or
couldn't start; `timeout` when it timed out. A cancelled run SHALL record none. The exit SHALL go where the step
routes it; unrouted, `failed` and `timeout` end the performance `failed` and `timed-out`.

#### Scenario: A step that succeeds
- **WHEN** the step `write`, with one exit, ends `succeeded`
- **THEN** its run records `Run.Exited` with exit `done`, in the batch of its end

#### Scenario: A step that times out
- **WHEN** the step `write` has `timeout: 1m` and no route for `timeout`, and its run goes on longer
- **THEN** its run ends `timed-out`, records exit `timeout`, the next step doesn't start, and the performance ends
  `timed-out` with `write`'s work held

#### Scenario: A timeout routed
- **WHEN** the step `write` has `next: {done: review, timeout: discard}` and its run times out
- **THEN** its run records exit `timeout`, and the performance ends `rejected` with its worktrees removed

#### Scenario: A step that fails
- **WHEN** the step `write`'s runner reports a failure, and `write` routes no `failed`
- **THEN** its run records exit `failed` with the failure's reason, and the performance ends `failed`

#### Scenario: A failure routed
- **WHEN** the step `test` has `next: {done: land, failed: fix}` and its run fails
- **THEN** its run records exit `failed`, and the step `fix` starts, built on the work so far

#### Scenario: A cancelled step
- **WHEN** a person presses Ctrl-C while the step `write` runs
- **THEN** its run ends `cancelled` and records no exit

#### Scenario: An exit chosen
- **WHEN** `review`'s agent calls Finish with `{exit: amend, reason: "the intro repeats itself"}` and its run succeeds
- **THEN** its run records `Run.Exited` with exit `amend` and that reason, and the step `rewrite` starts

### Requirement: A flow ends at one of three built-in ends
An exit MAY route to the reserved ends `land`, `discard` or `stop`. `land` SHALL land the work there, as a step with
no `next` does. `discard` SHALL end the performance `rejected` in the batch of the run's end, remove every worktree
it made, and leave the person's files unchanged. `stop` SHALL end it `stopped` at once, with nothing
after it run and its work held until `troupe accept <performance>` or `troupe discard <performance>` settles it.

#### Scenario: Discarding at an exit
- **WHEN** `review` in the flow `post` exits `reject`, routed to `discard`, after `write` changed `src/a.txt`
- **THEN** the performance ends `rejected` in the batch of `review`'s end, its worktrees are removed, and `src/a.txt`
  is unchanged in the person's files

#### Scenario: Landing at an exit
- **WHEN** the ask step `confirm` is answered `keep`, routed to `land`, after writer's work was approved to keep at the
  end
- **THEN** writer's work lands, and the performance ends `completed`

#### Scenario: A step named land
- **WHEN** a person sets a flow with a step whose id is `land`
- **THEN** it is refused, saying `land` is a built-in end of a flow

### Requirement: An agent at a step of several exits chooses one with Finish
An actor step with more than one exit it can choose (those other than `failed` and `timeout`) SHALL offer its run
Finish, whose `exit` can only be one of them and whose `reason` is required. Its run's success SHALL take the last
exit chosen, or exit `failed` with reason `exit-not-chosen` when none was. A step with one such exit SHALL offer no
Finish, and its run's success SHALL take that exit.

#### Scenario: Finish offers the step's exits
- **WHEN** the step `review` with exits `approve`, `amend` and `reject` starts
- **THEN** its agent is offered Finish, whose `exit` is one of `approve`, `amend` and `reject`

#### Scenario: Ending without choosing
- **WHEN** `review`'s agent ends its turn without calling Finish, and routes no `failed`
- **THEN** its run records exit `failed` with reason `exit-not-chosen`, and the performance ends `failed`

#### Scenario: A single named exit
- **WHEN** the step `check` has `next: {approve: land}` and its run succeeds
- **THEN** it isn't offered Finish, and its run exits `approve`

### Requirement: An exit is named by the name rule, and a tool step has only troupe's exits
An exit's name SHALL follow the name rule: lowercase letters, digits and `-`, starting with a letter, at most 64. A
tool step other than ask SHALL take only `done`, `failed` and `timeout` as exits; another key in its `next` SHALL be
refused, naming the step and the exits it takes.

#### Scenario: A wait with a named exit
- **WHEN** a person sets the wait step `pause`'s `next` to `{over: review}`
- **THEN** it is refused, saying a wait takes only `done`, `failed` and `timeout`

### Requirement: A step of several exits needs a runner that offers the step tools
A perform or rehearsal of a step with more than one exit it can choose, on a runner that doesn't offer the step
tools, SHALL be refused before anything is recorded, naming the step and the runner.

#### Scenario: A rehearsal on a runner without step tools
- **WHEN** the step `review` has exits `approve` and `amend`, its actor's runner doesn't offer the step tools, and a
  person runs `troupe perform post --rehearse`
- **THEN** it is refused, naming `review` and the runner, and nothing is recorded

### Requirement: A step's work goes on by its exit
A step's work SHALL go on to the next step when its run's exit routes to that step: the next step SHALL be built on
it, with nothing asked and no approval recorded. Its run's `Run.Exited` and the next run's `Run.Started`, whose
`came_from` names it, SHALL be the whole record that it went on. `troupe status` SHALL show such a step's changes as
`went on`.

#### Scenario: Two steps, no wait between them
- **WHEN** the step `write` ends `succeeded` with changes, and its `next` is `review`
- **THEN** its run records its end and `Run.Exited` `done` in one batch, and `review` starts at once on its work
- **AND** no `Run.ChangesApproved` or cue is recorded, and `perform` doesn't stop between the steps

#### Scenario: Status of a step whose work went on
- **WHEN** `write`'s work went on to `review`, and `review` failed
- **THEN** `troupe status <performance>` shows `write`'s changes as `went on` and `review`'s as `pending`

#### Scenario: A step that changed nothing
- **WHEN** the step `write` changes nothing and its `next` is `review`
- **THEN** `review` starts on the work before `write`, and `write`'s changes are `none`

#### Scenario: A route that lands through tool steps alone
- **WHEN** `write` changes `src/a.txt`, `review` changes nothing and goes on to the `ask` step `confirm`, whose `yes`
  routes to `land` and `no` to the actor step `fix`, and the person answers `yes`
- **THEN** `write`'s change lands by the landing check, and the performance ends `completed`
- **AND** answering `no` instead runs `fix` on that work, and the flow then lands both

### Requirement: A flow lands by the landing check
When a flow ends by landing, at a step with no `next` that exits `done` or at an exit routed to `land`, troupe SHALL
apply the performance's whole diff to the person's files by the landing check (spec: landing-check). A flow that ends
any other way, at `discard`, at `stop`, or at an unrouted `failed` or `timeout`, SHALL NOT reach the landing check.

#### Scenario: A flow landing cleanly
- **WHEN** writer and reviewer both change files, and reviewer, the last step, exits `done`
- **THEN** the theatre's files hold both steps' changes, unstaged, recorded as `Run.ChangesAccepted` on reviewer's run
  by troupe, and the performance ends `completed`

#### Scenario: A last step with no changes
- **WHEN** writer changes `src/a.txt` and the last step, tester, changes nothing
- **THEN** the landing check applies the performance's diff, and `src/a.txt` lands

#### Scenario: A landing that conflicts
- **WHEN** a flow's work conflicts with the person's `NOTES.md` at the landing
- **THEN** no file changes, the landing run records `Run.LandingConflicted` naming `NOTES.md`, `perform` exits 4, and
  the performance has no end

#### Scenario: A flow that stops
- **WHEN** a step's exit routes to `stop`
- **THEN** no landing check runs, and the performance's work is held for `troupe accept` or `troupe discard`

### Requirement: Tool steps after the last actor step land the work at the flow's end
When tool steps follow the flow's last actor step, the work SHALL go on through them, held by the last actor step's
run, and the person's files SHALL NOT change until the flow ends by landing. troupe SHALL check and apply the work
once, at the landing, with no approval kept for the end and no earlier check.

#### Scenario: An approval step after the last actor step
- **WHEN** the flow `review` runs `lead`, `reviewer`, then the ask step `approve`, whose `keep` routes to `land`, and
  the person answers `keep`
- **THEN** the work lands by the landing check, recorded as `Run.ChangesAccepted` on reviewer's run, and the
  performance ends `completed`

#### Scenario: A landing after a wait
- **WHEN** writer changes `src/a.txt` in the flow writer, wait 1h, and the wait is resumed once due
- **THEN** `src/a.txt` lands when the wait ends, recorded as `Run.ChangesAccepted` on writer's run
- **AND** nothing was recorded on writer's run between its end and the landing

#### Scenario: The person's files changed during a wait
- **WHEN** writer's work waits behind a wait until Monday, and the person changes `src/a.txt` on Saturday so the work
  no longer applies
- **THEN** on Monday the landing check records `Run.LandingConflicted` naming `src/a.txt` on writer's run, and resume
  exits 4

### Requirement: A flow's next move is decided over its steps and exits
What a step's end records with it, the landing check, and whether the next step starts SHALL be decided by the
flow's decider, over the step the flow is at and the step its exit routes to. A later kind of flow SHALL add places,
phases and rows to that decider, not checks beside it. A step paused on a cue SHALL be one of its phases, and resume
one of its commands.

#### Scenario: A middle step's work going on
- **WHEN** the step `write` ends with changes and its `next` is `review`
- **THEN** its end and its exit `done` are recorded in one batch, with no approval, and `review` starts on its work

#### Scenario: Ctrl-C between steps
- **WHEN** a person presses Ctrl-C after `write`'s end, before `review` starts
- **THEN** `review` doesn't start, and the performance ends `cancelled`

#### Scenario: perform leaving a flow with an error
- **WHEN** `review`'s worktree can't be made, and perform fails with that error
- **THEN** the error's fix also names `troupe accept <performance>` and `troupe discard <performance>`, which settle
  `write`'s work, once each

#### Scenario: A tool step's end lets the flow go on
- **WHEN** the wait `pause` ends and its `next` is `review`
- **THEN** `review` starts on the work so far, and nothing but the wait's end and exit is recorded for it

### Requirement: A failed or timed-out exit never lands
A `failed` or `timeout` exit SHALL NOT route to `land`: a step that failed or timed out didn't do what it was asked,
so its work never lands. Setting one SHALL be refused, naming the exit, with the fix to route it to a step,
`discard` or `stop`.

#### Scenario: A failed exit routed to land
- **WHEN** a person sets `write`'s `next` to `{done: review, failed: land}`
- **THEN** it is refused, naming `flows.post.steps.write.next.failed` and that a failed or timed-out step's work
  never lands, with the fix `troupe config set flows.post.steps.write.next.failed <step, discard or stop>`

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

### Requirement: An exit may lead back to an earlier step
An exit routed to a step that has already run SHALL run that step again, as a new run and a new visit of the step,
built on the work so far. The step SHALL be told the brief of the step whose exit routed to it, as any step is, and
its worktree SHALL hold the history of every earlier run, each visit in its own folder.

#### Scenario: Sent back to the writer
- **WHEN** the flow `post` runs `write`, then `review`, whose agent chooses `amend`, routed to `write`
- **THEN** `write` runs again as a new run, its worktree holds the work so far, its direction holds `review`'s brief in
  full, and its worktree holds `.troupe/performance/1-write/` and `.troupe/performance/2-review/`

#### Scenario: Round the loop and out
- **WHEN** `review` chooses `amend`, `write` runs again, and `review`'s second run chooses `approve`, routed to `land`
- **THEN** the work lands, and the performance ends `completed` after four runs

### Requirement: Each run of a step is a visit, numbered from 1
Each run of a step SHALL be a visit of it, numbered from 1 in the order the step's runs started. Its history folder
SHALL be `.troupe/performance/<seq>-<step id>/`, `seq` counting every run of the performance. Status and logs SHALL
name a run's step with its visit from the second, as `step write, visit 2`.

#### Scenario: A second visit's folder
- **WHEN** `review`'s second visit is the fourth run, after `write`, `review` and `write`
- **THEN** its worktree holds `.troupe/performance/1-write/`, `2-review/` and `3-write/`

#### Scenario: Status names the visit
- **WHEN** a person runs `troupe status` while `write`'s second visit runs
- **THEN** it names the run's step as `step write, visit 2`

### Requirement: A step's read-back names its visit
Each earlier step's `step.json` SHALL hold `visit`, the visit its run was of its step, from 1.

#### Scenario: A second visit read back
- **WHEN** `review`'s second visit reads `.troupe/performance/3-write/step.json`
- **THEN** it reads step `write`, seq 3 and visit 2

#### Scenario: A first visit read back
- **WHEN** `review` reads `.troupe/performance/1-write/step.json`
- **THEN** it reads step `write`, seq 1 and visit 1

### Requirement: Every step has a visit limit
Every step SHALL have a visit limit, the lower of the setting `step_visits` and the step's `visits` (a whole number
from 1), with its source: `step` when the step's is the lower or equal, `env` when `TROUPE_SETTING_STEP_VISITS` is,
else `default`. `Performance.Started` SHALL record each step's limit and source, the rehearsal SHALL show them, and a
performance SHALL keep the limits its start recorded.

#### Scenario: The default
- **WHEN** a person rehearses the flow `post`, no step sets `visits`, and `TROUPE_SETTING_STEP_VISITS` is unset
- **THEN** each step shows `visits: at most 10 runs in one performance (troupe's default)`

#### Scenario: A step tightens it
- **WHEN** `review` sets `visits: 3`, and `TROUPE_SETTING_STEP_VISITS` is unset
- **THEN** `review`'s limit is 3, source `step`, and `write`'s is 10, source `default`

#### Scenario: The environment is lower than the step
- **WHEN** `review` sets `visits: 8`, and `TROUPE_SETTING_STEP_VISITS` is `5`
- **THEN** `review`'s limit is 5, source `env`

#### Scenario: A step's visits of 0
- **WHEN** a person sets `flows.post.steps.review.visits` to `0`
- **THEN** it is refused, naming `flows.post.steps.review.visits` and that it's a whole number from 1

#### Scenario: The limit stays the start's
- **WHEN** `TROUPE_SETTING_STEP_VISITS` is `5` when `post` starts and `2` when it's resumed
- **THEN** each step's limit stays the one its start recorded

### Requirement: The visit past the limit doesn't run
When a run's exit routes to a step that has had its limit's visits, that step SHALL NOT run again: the run SHALL
record, in its end's batch, `Run.Exited` `failed` by troupe, reason `visit-limit`, naming the step, the visit, the
limit and the exit chosen, and its `failed` route SHALL be taken. Unrouted, or routed to a step past its limit too,
the performance SHALL end `failed`, work held, with no further routing.

#### Scenario: Ten amends
- **WHEN** `review` routes `amend` to `write`, `write` has had its 10 visits, and `review`'s tenth run chooses `amend`
- **THEN** `write` doesn't run, `review`'s run records exit `failed` by troupe with reason `visit-limit`, naming step
  `write`, visit 11, limit 10 and the chosen exit `amend`, and the performance ends `failed` with its work held

#### Scenario: A failed exit routed on
- **WHEN** `review` has `next: {approve: land, amend: write, failed: escalate}`, and its `amend` reaches `write` past
  its limit
- **THEN** `review`'s run exits `failed` with reason `visit-limit`, and the step `escalate` starts

#### Scenario: A failed exit routed past its limit too
- **WHEN** `review` has `next: {approve: land, amend: write, failed: write}`, and its `amend` reaches `write` past its
  limit
- **THEN** `review`'s run exits `failed` with reason `visit-limit`, nothing more runs, and the performance ends
  `failed` with its work held, naming `write`

#### Scenario: Said on standard error
- **WHEN** the visit limit stops `review`'s `amend` to `write`
- **THEN** standard error says `review` chose `amend`, which goes to `write`, that `write` has already run its limit
  of 10 times and what set it, and that `review` takes its `failed` exit instead (`visit-limit`), with the full
  command that raises the limit and the one that routes `review`'s `failed` exit
