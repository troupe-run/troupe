# Spec Delta

## MODIFIED Requirements

### Requirement: Stopping a subscription never waits silently or indefinitely
Waiting for a subscription's work to end SHALL be bounded by `SUBSCRIBE_STOP_TIMEOUT_SECONDS`. If the wait lasts the
store's lock-announce interval, it SHALL be announced. If it reaches the bound, stopping SHALL fail with
`events.subscription-not-stopped`, naming the events directory, how long it waited and the fix, and SHALL have
announced the wait first, however late its first look at the subscription's work came. It SHALL never return as
though the subscription had stopped.

#### Scenario: Subscription work that doesn't end
- **WHEN** a subscription's work doesn't end once it is stopped, with `SUBSCRIBE_STOP_TIMEOUT_SECONDS` set to 0.5 s
- **THEN** the wait is announced once, naming the events directory
- **AND** stopping fails with `events.subscription-not-stopped` after between 0.5 s and 0.5 s plus an allowance for a
  loaded machine
- **AND** the error validates against the protocol's error schema

#### Scenario: The first look comes after the bound
- **WHEN** a subscription's work doesn't end once it is stopped, and the stop first looks at it only after
  `SUBSCRIBE_STOP_TIMEOUT_SECONDS` has passed
- **THEN** the wait is announced once, naming the events directory, before stopping fails with
  `events.subscription-not-stopped`
