## MODIFIED Requirements

### Requirement: Logs read a run's events in order
`logs` SHALL return a run's log: its events in `seq` order and its recorded notices, in the order they were recorded,
each with the time it was recorded. With `follow`, it SHALL send each new event and each new recorded notice as an
update as it is recorded, and SHALL stop when the run ends or stops being `running`, saying why.

#### Scenario: Logs of an ended run
- **WHEN** a person asks for the logs of a run with five events
- **THEN** the five events are returned in `seq` order

#### Scenario: Logs of a run that raised a notice
- **WHEN** a person asks for the logs of a run that sent `init`, a `retry` event and a result
- **THEN** the log holds `init`, the `retry` event, the `run.retrying` notice and the result, in that order

#### Scenario: Following a run
- **WHEN** a person follows the logs of a running run from another terminal
- **THEN** each event is shown as it is recorded
- **AND** following stops when the run's end is recorded

#### Scenario: Following shows a notice as it is recorded
- **WHEN** a person follows the logs of a running run from another terminal, and the run falls silent
- **THEN** the `run.silent` notice is sent as an update once it is recorded, among the run's events

#### Scenario: Following shows events as they are recorded
- **WHEN** a person follows a running run's logs from another process, with the store's fallback poll and check
  intervals set past the test's length and following's run check set to 60 s, and the run's process records each
  event only once following has shown the event before it, five times, and then, while no delay so far is under
  0.5 s, once more at a time for up to a 60 s allowance for a slow stretch
- **THEN** each event is shown before the next one is recorded, so following woke on that event's own write rather
  than on a later event or a timer, and within 30 s of the OS's own report of the write, on a watch independent of
  the store's
- **AND** an OS that reports nothing for 120 s after the write, on the independent watch too, skips the test naming
  the OS's silence, not following's; a write the independent watch reported and following didn't show still fails
- **AND** the fastest of the delays is within 0.5 s of the OS reporting the write on that watch, rather than measured
  from the event's recorded time, and the median of the first five is within 0.5 s of it plus an allowance for a loaded
  machine

#### Scenario: Following an interrupted run
- **WHEN** a person follows the logs of a run that is `interrupted`
- **THEN** the recorded events are shown and following stops at once with the notice `run.interrupted`
