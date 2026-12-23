## RENAMED Requirements

- FROM: `### Requirement: Every step is reached from start, and no step reaches itself`
- TO: `### Requirement: Every step is reached from start, and every loop has a way out`

## MODIFIED Requirements

### Requirement: Perform names each step as it starts
For a flow, `perform` SHALL send the performance's start once, naming the flow and its number of steps, then each
step's run id, step id and visit as the step starts. The CLI SHALL write `troupe: performance <id> (<flow>, <n> steps)
starting`, then `troupe: step <step id>: run <id> starting` for a step's first visit, and `troupe: step <step id>
(visit <n>): run <id> starting` from its second, with no step number. A one-actor perform's line SHALL name no step.

#### Scenario: Progress through a flow
- **WHEN** a person performs the flow `review` (`write`, then `review`)
- **THEN** standard error names the performance and `review, 2 steps`, then `step write`, then `step review`, each
  with its run id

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

## ADDED Requirements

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
