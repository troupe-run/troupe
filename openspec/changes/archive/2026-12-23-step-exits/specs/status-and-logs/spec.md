## ADDED Requirements

### Requirement: Status and logs show each step's exit and where it went
`troupe status <performance>` and `troupe logs <performance>` SHALL show, for each step's run that took an exit, the
exit, its reason when it has one, and where it went: the step after it, or the end it reached. A performance that
ended at an exit SHALL say so with its outcome, and one ended `failed`, `timed-out` or `stopped` SHALL name
`troupe accept <performance>` and `troupe discard <performance>`. Status's JSON SHALL carry each run's exit and reason.

#### Scenario: A step that chose an exit
- **WHEN** `review`'s agent chose `amend` with reason "the intro repeats itself", and `rewrite` ran next
- **THEN** status shows `review` exited `amend` ("the intro repeats itself") on to `rewrite`

#### Scenario: A timed-out performance
- **WHEN** the step `write` exited `timeout` with nothing routed
- **THEN** status shows the performance `timed-out` at `write`, with its work held, naming `troupe accept
  <performance>` and `troupe discard <performance>`

#### Scenario: An exit that discarded
- **WHEN** `review` exited `reject`, routed to `discard`
- **THEN** status shows the performance `rejected` at `review`'s exit `reject`, with nothing to do

#### Scenario: A stopped performance
- **WHEN** the performance p3's step `review` exited `hold`, routed to `stop`
- **THEN** status reads `p3 stopped at step review (exit hold): troupe accept p3 or troupe discard p3`
