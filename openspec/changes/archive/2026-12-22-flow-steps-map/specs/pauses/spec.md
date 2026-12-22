# Spec Delta

## MODIFIED Requirements

### Requirement: Perform exits 4 at a pause
Once a pause is recorded, `perform` SHALL stop straight away, without running the next step, and exit 4 (`WAITING`).
It SHALL write the step's waiting line, as status shows it, after `troupe: ` to standard error, and on standard
output that the performance waits and the command that carries it on.

#### Scenario: Performing a flow that waits
- **WHEN** a person performs the flow `write`, `pause` (wait 10m), `review`, and writer succeeds
- **THEN** writer's work goes on, `pause` records its pause, standard error says `step pause (wait): waiting until
  <time>`, reviewer doesn't start, perform says to run `troupe resume <performance>` and exits 4, and the performance
  has no end

#### Scenario: Performing an actor that waits mid-step
- **WHEN** a person performs tester, which calls `wait` for 15m halfway through
- **THEN** perform writes `troupe: tester called wait: waiting until 14:47`, says to run `troupe resume
  <performance>`, and exits 4, and tester's run has no end and reaches no gate

#### Scenario: A flow's step that waits mid-step
- **WHEN** a person performs a flow whose step `write`'s writer calls `wait` for 15m
- **THEN** perform writes `troupe: step write: writer called wait: waiting until 14:47` and exits 4

### Requirement: Status shows what a waiting performance waits for
A paused performance's state SHALL be `waiting`, its summary's cue naming the step's id, the tool, the actor
mid-step, and the instant it's due. The CLI SHALL show `step <step> (<tool>): waiting
until <time>` for a tool step (no brackets when the id is the tool's name), `step <step>: <actor> called <tool>: ...`
mid-step in a flow and `<actor> called <tool>: ...` for one actor's, and `due since <time>` once due: the time of day
alone when it's today in the reader's zone, else with its date.

#### Scenario: A wait shown before it's due
- **WHEN** a person runs `troupe status` at 14:25 while a flow waits at its step `pause`, a wait, until 14:32 today
- **THEN** the performance's line says `step pause (wait): waiting until 14:32`

#### Scenario: A wait shown once it's due
- **WHEN** a person runs `troupe status` at 14:40 for the same performance
- **THEN** its line says `step pause (wait): due since 14:32`

#### Scenario: A wait-until shown before tomorrow's time
- **WHEN** a person runs `troupe status` at 10:00 on 6 December while a flow waits at its step `monday`, a
  `wait-until`, until 09:00 on 7 December
- **THEN** the performance's line says `step monday (wait-until): waiting until 2026-12-07 09:00`

#### Scenario: A step named for its tool
- **WHEN** a flow waits at its step `wait`, a wait, until 14:32 today, and a person runs `troupe status` at 14:25
- **THEN** the performance's line says `step wait: waiting until 14:32`

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` while a flow waits at its step `pause`
- **THEN** the performance's state is `waiting`, and its cue names the step `pause`, `wait` and the instant it's due

#### Scenario: A mid-step wait shown
- **WHEN** a person runs `troupe status` at 14:35 while tester, the flow's step `test`, waits mid-step until 14:47
  today
- **THEN** the performance's line says `step test: tester called wait: waiting until 14:47`, and its JSON cue names
  the step `test`, `tester`, `wait` and the instant
