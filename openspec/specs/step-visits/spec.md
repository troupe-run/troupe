# step-visits Specification

## Purpose
Capability: `cap:flows`, `cap:performance`

Lets a flow's exits lead back to an earlier step, so work can go round a loop, such as write and review, until it's
approved. Each run of a step is a visit, numbered from 1, and every step has a visit limit: the visit past it doesn't
run, so a loop that never settles ends the performance failed instead of running forever.

## Requirements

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
