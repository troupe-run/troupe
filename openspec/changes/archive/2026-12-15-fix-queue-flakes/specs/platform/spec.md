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
- **THEN** the wait returns saying something changed, within 30 s of a second, independent watch's report of it
- **AND** an OS that reports nothing for 120 s after the change, on the watch and on the second watch alike, skips the
  test naming the OS's silence, not a lost change; a change the second watch reported and the wait didn't still fails

#### Scenario: A file is removed
- **WHEN** a file in a watched directory is removed while a process waits
- **THEN** the wait returns, saying something changed, within 30 s of a second, independent watch's report of it
- **AND** an OS that reports nothing for 120 s after the change, on the watch and on the second watch alike, skips the
  test naming the OS's silence, not a lost change; a change the second watch reported and the wait didn't still fails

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

### Requirement: Watching uses bounded resources
Watching a directory SHALL hold a fixed number of OS handles, whatever the number of files in the directory.
Closing a watch SHALL release them and SHALL wake any wait on it.

#### Scenario: A directory with many files
- **WHEN** a directory holding 10,000 files, more than the default open-file limit on Linux and macOS, is watched,
  and one of them grows
- **THEN** the watch is set up and the wait returns, saying something changed, waiting up to 30 s past the 120 s a
  second, independent watch of the directory has to report it
- **AND** when neither watch reports the change, the test skips naming the OS's silence; a wait that saw nothing
  while the second watch reported the change still fails, as a watch the file limit broke

#### Scenario: Closing wakes a waiter
- **WHEN** a watch is closed while another thread waits on it
- **THEN** that wait returns at once

### Requirement: A directory that can't be watched fails clearly
When a directory can't be watched (it doesn't exist, the OS refuses the watch or has no watches left, or the
platform's watching service won't start), watching SHALL fail with an error naming the directory and the reason,
never return a watch that doesn't wake.

#### Scenario: The directory doesn't exist
- **WHEN** a directory that doesn't exist is watched
- **THEN** watching fails with an error naming the directory

#### Scenario: The OS refuses the watch
- **WHEN** the OS refuses to set up the watch
- **THEN** watching fails with an error naming the directory and the OS's reason

#### Scenario: The watched directory is removed
- **WHEN** the watched directory is removed, including on Windows while the watch still holds it open and it is
  pending deletion
- **THEN** the next wait fails with an error saying the directory is missing, not that it can't be watched
- **AND** a wait during the removal returns within 30 s of a second, independent watch's report of it, and an OS that
  reports nothing for 120 s on either skips the test naming the OS's silence
