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
