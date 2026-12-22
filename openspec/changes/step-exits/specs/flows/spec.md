## MODIFIED Requirements

### Requirement: Performing a flow runs its steps in order
`troupe perform <name>` SHALL perform the flow when `<name>` is a flow, recording one performance and running its
steps from `start` as runs, one after another, each the step the exit before it routes to, until an exit reaches an
end, a gate waits or a step pauses. A rehearsal SHALL check every step, show `start` and each step as its run would
start, with its performer or tool and each exit's route, the built-in ends included, and run nothing; one refusal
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
- **THEN** `rewrite` doesn't run, and `review`'s gate lands the work

### Requirement: A step's next names the step its done exit goes on to
A step's `next` SHALL be one step id or built-in end, its single exit `done` routed there, or a map from exit names
to routes, each exactly one step of the same flow or one of `land`, `discard` and `stop`. A list, an empty route, or
a route naming nothing SHALL be refused, naming the flow, the step and the exit. A step with no `next`, or whose map
routes only `failed` and `timeout`, SHALL have the single exit `done`, which lands the work.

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
- **THEN** it exits `done`, and the work lands at `write`'s gate

### Requirement: Every step is reached from start, and no step reaches itself
Every step of a flow SHALL be reached from `start` by following its exits' routes. A step nothing reaches, and a cycle
through any exits, SHALL each be refused when the flow is set, merged or swept, naming the flow, the steps and the
edges, each edge with its exit when it isn't `done`. A merge whose sides each keep the flow whole but together leave
either SHALL be a conflict.

#### Scenario: A step nothing reaches
- **WHEN** a person sets the flow `post` with `start: write`, `write: {performer: writer}` and `review: {performer:
  reviewer}`
- **THEN** it is refused, naming the step `review` and that nothing reaches it from `start: write`

#### Scenario: A cycle
- **WHEN** a person sets the flow `post` whose `write` goes on to `review` and `review`'s `amend` goes on to `write`
- **THEN** it is refused, naming the cycle `write → review → (amend) write`, and nothing is recorded

#### Scenario: A step reached only on a branch
- **WHEN** `review`'s `amend` exit is the only route to `rewrite`
- **THEN** config holds the flow: `rewrite` is reached from `start`

#### Scenario: A merge that leaves a step unreached
- **WHEN** one side of a merge removes `write`'s `next`, and the other adds the step `review` that only `write`'s
  `next` reached
- **THEN** the merge is a conflict at `flows.post.steps.write.next`, which both sides changed, and taking the side
  that removed it leaves a flow refused for the step `review` that nothing reaches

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

### Requirement: Before the last step, approving lets the work go on
At a step whose exit routes on to a step from which another actor step can be reached, approving its gate SHALL record
`Run.ChangesApproved` on the step's run, carrying the approval, and the step the exit routes to SHALL start. troupe
SHALL approve such a gate when the step's changes apply to the performance's work so far. A step that changes nothing
SHALL reach no gate, and the next step SHALL start. A tool step has no gate.

#### Scenario: troupe lets a step through
- **WHEN** step `write` of `write → review` succeeds with changes and its approvers are the default
- **THEN** `write`'s run records `Run.ChangesApproved` with troupe's approval in role `troupe`, and `review` starts

#### Scenario: A person first, mid-flow
- **WHEN** step `write` of `write → review` succeeds with changes and its approvers are `[director]`
- **THEN** a cue is raised for `director`, `review` doesn't start, `perform` exits 4, and the performance has no end

#### Scenario: A gate before a tool step
- **WHEN** `write` of writer, wait 10m, reviewer succeeds with changes and its approvers are `[director]`
- **THEN** a cue is raised for `director` at writer's end, and the wait doesn't start until it's approved

### Requirement: The last step's gate lands the whole flow
An actor step's gate SHALL land the work when its run's exit routes to `land` or is the `done` of a step with no
`next`, and SHALL be passed whenever the performance has changes, even if that step had none. Keeping the work SHALL
apply the performance's whole diff to the person's files, all or nothing, as `Run.ChangesAccepted` on that step's
run, and a conflict SHALL pass to `director`. An exit to `discard` or `stop`, or `failed` or `timeout`, SHALL reach
no gate.

#### Scenario: A flow landing
- **WHEN** writer and reviewer both change files and troupe keeps the work at reviewer's gate
- **THEN** the theatre's files hold both steps' changes, and the performance ends `completed`

#### Scenario: A last step with no changes
- **WHEN** writer changes `src/a.txt` and the last step, tester, changes nothing
- **THEN** tester's gate is passed with the performance's diff, and `src/a.txt` lands

#### Scenario: A landing after a wait
- **WHEN** writer changes `src/a.txt` in the flow writer, wait 1h, and the wait is resumed once due
- **THEN** `src/a.txt` lands when the wait ends, recorded as `Run.ChangesAccepted` on writer's run

#### Scenario: An exit that lands
- **WHEN** `review`'s run exits `approve`, routed to `land`, with the default approvers
- **THEN** troupe keeps the performance's work at `review`'s gate, and the performance ends `completed`

#### Scenario: An exit that discards reaches no gate
- **WHEN** `review`'s run exits `reject`, routed to `discard`, and its actor's approvers are `[director]`
- **THEN** no cue is raised, and the performance ends `rejected`

### Requirement: Approving the last actor step before tool steps keeps its work at the end
When an actor step's exit routes on to steps from which no actor step can be reached, approving its gate SHALL record
`Run.ChangesApproved` marked as kept at the end, carrying the approval, and the next step SHALL start. The person's
files SHALL NOT change until an exit lands; troupe SHALL then apply the work as the landing, without asking again. A
later exit to `discard` SHALL discard the work kept, and one to `stop`, or `failed` or `timeout` unrouted, SHALL
hold it.

#### Scenario: troupe's check before a wait
- **WHEN** writer, the last actor step before a wait, ends with changes that apply cleanly, with the default approvers
- **THEN** writer's run records `Run.ChangesApproved` kept at the end, by troupe, the wait pauses, and the files are
  unchanged

#### Scenario: A person approves on Friday
- **WHEN** director approves writer's cue on Friday before a wait until Monday, and the wait is resumed on Monday
- **THEN** writer's work lands on Monday without a second cue, and the performance ends `completed`

#### Scenario: An ask after the work that discards it
- **WHEN** writer's work was approved to keep at the end, and the ask step after it is answered `throw-away`, routed
  to `discard`
- **THEN** nothing lands, writer's worktree is removed, and the performance ends `rejected`

### Requirement: A stopped flow stops whole
Rejecting a step SHALL end the performance `rejected` and remove every worktree it made. A step whose exit is `failed`
or `timeout` and unrouted, or routes to `stop`, SHALL end it with nothing after it run (`cancelled` for Ctrl-C), and
its work so far SHALL be accepted or discarded only as a whole, through the performance: naming one of its runs SHALL
be refused with `performance.settled-whole`, whose fix names what the flow's state allows. A waiting performance SHALL
NOT time out.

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

## ADDED Requirements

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

### Requirement: A step's gate follows the exit it took
Whether an actor step's gate lands the work, lets it go on, or keeps it until the flow lands SHALL follow the exit its
run took and where that exit routes, not the step's place in the flow. The rehearsal and a cue SHALL say which: a cue
at a step whose exit lands says approving keeps the work, and one whose exit goes on names the step it goes on to. A
`failed` or `timeout` exit SHALL NOT route to `land`, as it reaches no gate.

#### Scenario: The same step, two exits
- **WHEN** `review`'s `approve` routes to `land` and `amend` to `rewrite`, an actor step, and its actor's approvers
  are `[director]`
- **THEN** after `approve`, director's cue says approving keeps the flow's work; after `amend`, it says approving lets
  the work go on to `rewrite`

#### Scenario: A failed exit routed to land
- **WHEN** a person sets `write`'s `next` to `{done: review, failed: land}`
- **THEN** it is refused, naming `flows.post.steps.write.next.failed` and that a failed or timed-out step lands
  nothing, as no gate approved it, with the fix `troupe config set flows.post.steps.write.next.failed <step, discard
  or stop>`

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
