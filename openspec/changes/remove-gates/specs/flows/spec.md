## ADDED Requirements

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
- **THEN** it is refused, naming the step and saying a step has no approvers: an approval is a step whose exits are
  its outcomes

#### Scenario: A tool step set by command
- **WHEN** a person runs `troupe config set 'flows.review.steps.pause={"tool": "wait", "with": {"for": "10m"},
  "next": "review"}'` and `troupe config set flows.review.steps.write.next pause`
- **THEN** config holds the flow `review` with the tool step `pause` between `write` and `review`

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

### Requirement: A tool step passes the work before it on
A tool step SHALL change no files. The step after it SHALL be built on the performance's work so far, as it was before
the tool step, and the work SHALL be held by the step that last had it.

#### Scenario: Building on the work across a wait
- **WHEN** writer changes `src/a.txt`, a wait ends, and reviewer starts
- **THEN** reviewer's worktree holds writer's change to `src/a.txt`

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

## REMOVED Requirements

### Requirement: Before the last step, approving lets the work go on
**Reason**: Gates are removed (#898): there's no gate between steps. A step's work goes on by its exit, with no
approval.
**Migration**: None needed. "A step's work goes on by its exit" replaces it; to approve mid-flow, add an approval step,
such as an `ask` step whose choices are its exits.

### Requirement: The last step's gate lands the whole flow
**Reason**: Gates are removed (#898): troupe's keep is the landing check (spec: landing-check).
**Migration**: None needed. "A flow lands by the landing check" replaces it.

### Requirement: Approving a waiting step carries the flow on
**Reason**: `troupe approve` is removed (#898), and no step waits at a gate.
**Migration**: A flow that waits on an approval step's question is carried on by `troupe answer` (spec: questions).

### Requirement: A step's gate is part of the step
**Reason**: Gates are removed (#898): a step ends at its exit, which routes on at once.
**Migration**: None needed. To wait for a person before a later step, put an approval step before it.

### Requirement: Approving the last actor step before tool steps keeps its work at the end
**Reason**: Gates are removed (#898), so there's no approval kept for the end: the work lands once, at the landing.
**Migration**: None needed. "Tool steps after the last actor step land the work at the flow's end" replaces it.

### Requirement: The landing checks the work again at the flow's end
**Reason**: The landing check now runs once, at the landing (spec: landing-check); there's no earlier check to repeat.
**Migration**: None needed. A conflict at the landing records `Run.LandingConflicted`, settled with `troupe accept` or
`troupe discard`.

### Requirement: A run approved to keep at the end is settled at the landing
**Reason**: `Run.ChangesApproved`, and its approval kept for the end, are removed (#898).
**Migration**: None needed. The landing run's work is settled by the landing check, or by an accept or a discard of
the performance.

### Requirement: A flow's next move is decided over its positions
**Reason**: Restated without troupe's turn at a gate (#898) as "A flow's next move is decided over its steps and
exits".
**Migration**: None needed.

### Requirement: A step's gate follows the exit it took
**Reason**: Gates are removed (#898): no step has a gate to follow its exit. Where the work goes still follows the
exit: on to the step it routes to, or to the landing check at `land`.
**Migration**: None needed. "A step's work goes on by its exit" and "A flow lands by the landing check" replace it,
and "A failed or timed-out exit never lands" keeps its refusal.
