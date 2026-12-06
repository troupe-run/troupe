## MODIFIED Requirements

### Requirement: A pause is recorded with its cue
A tool that pauses SHALL record a pause on its run, with its cue: for a time, the absolute instant it's due, with the
offset of the machine that recorded it, so it holds on any machine that reads it. The run SHALL have no end while it's
paused.

#### Scenario: A wait recorded
- **WHEN** a flow's step 2 is `wait` for 10m, and it starts at 14:22 in Sydney
- **THEN** step 2's run records a pause whose cue is a time due at `2026-12-05T14:32:00+11:00`, and no end

#### Scenario: A wait-until recorded
- **WHEN** a flow's step 2 is `wait-until` `09:00`, and it starts at 10:00 on 6 December in Sydney
- **THEN** step 2's run records a pause whose cue is a time due at `2026-12-07T09:00:00+11:00`, and no end

#### Scenario: Resumed on a machine in another zone
- **WHEN** that pause is resumed on a machine in Europe/London at 22:00 on 6 December, London time
- **THEN** it's due, since `2026-12-07T09:00:00+11:00` is 22:00 on 6 December in London, and the flow carries on

### Requirement: Status shows what a waiting performance waits for
A paused performance's state SHALL be `waiting`, and its summary SHALL carry its cue: the step, the tool and the
instant it's due. The CLI SHALL show it as `step <k>/<n> <tool>: waiting until <time>` before it's due, and `due since
<time>` once it is: the time of day alone when it's today in the reader's zone, else with its date.

#### Scenario: A wait shown before it's due
- **WHEN** a person runs `troupe status` at 14:25 while a flow waits at step 2 of 3 until 14:32 today
- **THEN** the performance's line says `step 2/3 wait: waiting until 14:32`

#### Scenario: A wait shown once it's due
- **WHEN** a person runs `troupe status` at 14:40 for the same performance
- **THEN** its line says `step 2/3 wait: due since 14:32`

#### Scenario: A wait-until shown before tomorrow's time
- **WHEN** a person runs `troupe status` at 10:00 on 6 December while a flow waits at step 2 of 3 on `wait-until`
  until 09:00 on 7 December
- **THEN** the performance's line says `step 2/3 wait-until: waiting until 2026-12-07 09:00`

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` while a flow waits at step 2
- **THEN** the performance's state is `waiting`, and its cue names step 2, `wait` and the instant it's due
