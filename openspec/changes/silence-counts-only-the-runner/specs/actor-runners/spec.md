## MODIFIED Requirements

### Requirement: Silence and retries are announced, never waited out silently
While a run is going, the host SHALL announce when no event has arrived for the silence threshold, and SHALL
announce each `retry` event as it arrives, through a callback the caller supplies. Each announcement SHALL be a
notice in the protocol's notice shape, with a code declared in one place. Only time the host spends waiting for the
runner's next message SHALL count towards the threshold: time troupe spends on its own work, setting up or starting
the run or handling an event, SHALL NOT.

#### Scenario: Runner goes quiet
- **WHEN** a runner sends no event for longer than the silence threshold
- **THEN** the host announces that the run has been silent and for how long

#### Scenario: Engine is retrying
- **WHEN** a runner sends a `retry` event
- **THEN** the host announces the attempt and the reason

#### Scenario: Announcements match the notice schema
- **WHEN** the host announces a silence or a retry
- **THEN** the notice validates against the protocol's notice schema and its code is a declared notice code

#### Scenario: A slow start isn't the runner's silence
- **WHEN** troupe takes longer than the silence threshold to set up and start a run, and the runner then sends its
  events promptly
- **THEN** the host announces no silence

#### Scenario: Handling an event isn't the runner's silence
- **WHEN** the caller takes longer than the silence threshold to handle one of a run's events, and the runner sends
  its next event promptly
- **THEN** the host announces no silence

#### Scenario: Only waiting since the last event counts
- **WHEN** a runner sends an event, then nothing for longer than the silence threshold, while troupe handled its
  events quickly
- **THEN** the host announces the silence once, naming about how long troupe waited since that event

#### Scenario: A transcript record isn't an event
- **WHEN** a runner sends only transcript records for longer than the silence threshold
- **THEN** the host announces the silence
