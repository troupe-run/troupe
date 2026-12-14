## MODIFIED Requirements

### Requirement: A directory can be watched for changes
Watching a directory SHALL wake a waiter when a file directly inside it is created, grows, is replaced or is
removed, by any process. A change made between two waits SHALL NOT be lost: the next wait returns at once. A wait
SHALL take a timeout and SHALL say whether anything changed. It MAY report a change that wasn't one, never miss one.

#### Scenario: Another process appends to a file
- **WHEN** a process waits on a watched directory and another process appends a line to a file in it, five times,
  and then, while no delay so far is under 0.25 s, once more at a time for up to a 60 s allowance for a slow stretch
- **THEN** each wait returns saying something changed, the fastest of the delays is within 0.25 s of the OS reporting
  the append, on a second, independent watch of the directory, and the median of the first five is within 0.25 s of
  it plus an allowance for a loaded machine

#### Scenario: Another process creates a file
- **WHEN** a process waits on a watched directory and another process creates a file in it
- **THEN** the wait returns saying something changed, before its timeout

#### Scenario: A file is removed
- **WHEN** a file in a watched directory is removed while a process waits
- **THEN** the wait returns, saying something changed

#### Scenario: A change between waits is kept
- **WHEN** another process appends to a file in a watched directory while nobody is waiting, and half a second later
  a process waits with a timeout of zero, and, while that wait hasn't reported a change, the same again for up to a
  60 s allowance for a slow stretch
- **THEN** a wait with a timeout of zero says something changed, and every change a zero-timeout wait didn't report
  yet is reported by the next wait that has a timeout, within 30 s of a second, independent watch's report of it
- **AND** an OS that reports nothing for 120 s after the change, on the watch and on the second watch alike, skips the
  test naming the OS's silence, not a lost change; a change the second watch reported and the wait didn't still fails

#### Scenario: Nothing changes
- **WHEN** a process waits on a watched directory with a timeout and nothing in it changes, waiting again after any
  wait that reports a change that wasn't one, for up to a 60 s allowance for a slow stretch
- **THEN** a wait returns after the timeout, saying nothing changed

#### Scenario: The platform's own wait ends early
- **WHEN** the platform's wait gives up before the timeout has passed by `time.monotonic()`, as Windows' timer can,
  or reports ready with nothing to read, as Linux's `poll` can
- **THEN** the wait waits again for what is left, and returns no earlier than its timeout
