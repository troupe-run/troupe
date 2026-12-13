## MODIFIED Requirements

### Requirement: A subscription delivers other writers' events as they're recorded
A subscription to the event store SHALL deliver every new event, whoever wrote it (this process, another process, or
git bringing in segments), within a bound, without the subscriber or the store looking for it on a timer. Subscribers
SHALL see only the store port's subscription, never how a store learns of writes.

#### Scenario: Another process records events
- **WHEN** a process subscribes to the store, with `SUBSCRIBE_POLL_SECONDS` and `SUBSCRIBE_CHECK_SECONDS` set to
  780 s, longer than the test can last, and another process records an event, five times, and then, while no delay
  so far is under 0.25 s, once more at a time for up to a 60 s allowance for a slow stretch
- **THEN** each event reaches the subscriber within 30 s of the OS's own report of its append, on a watch independent
  of the store's, the fastest of the delays, measured from when the writer's append returned, is under 0.25 s, and the
  median of the first five is within 0.25 s plus an allowance for a loaded machine
- **AND** an OS that reports nothing for 120 s after an append is named as the OS's silence, not the store's

#### Scenario: The same guarantee through the port
- **WHEN** the installed store is loaded by name through the port with its defaults, and another process records an
  event while a subscriber waits, five times, and then, while no counted delay so far is under 0.25 s, once more at
  a time for up to a 60 s allowance for a slow stretch, where a delay counts when its event was recorded less than
  `SUBSCRIBE_POLL_SECONDS` minus 0.25 s after the subscriber was last notified, subscribing afresh, which counts as a
  notification, whenever the store says it now polls
- **THEN** each event reaches the subscriber, the fastest counted delay, measured from when the writer's call to
  record it returned, is under 0.25 s, so a store that only polls can't pass, and the median of the first five delays
  is within 0.25 s plus an allowance for a loaded machine

#### Scenario: The text store's first write creates its events directory
- **WHEN** a process subscribes to a text store that has no events yet, and another process records the first event
- **THEN** the event reaches the subscriber, though the events directory didn't exist when it subscribed

#### Scenario: The text store does no work while nothing is recorded
- **WHEN** a process subscribes to a text store, with `SUBSCRIBE_CHECK_SECONDS` set to 60 s, and nothing is recorded
  for 2 s
- **THEN** the store reads a segment in that time only after its watch reports a change, once for each report, which
  the OS may make late for a change made earlier, and never on a timer
