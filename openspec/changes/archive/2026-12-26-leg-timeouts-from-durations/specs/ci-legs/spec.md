# Spec Delta

## ADDED Requirements

### Requirement: Each OS's legs have a limit with stated headroom
Each check leg SHALL be cancelled at its OS's limit, written once in CI's workflow. Each limit SHALL be at least 1.5
times the slowest passing leg of that OS in the two weeks before it was set, rounded up to a multiple of 5 minutes. The
workflow SHALL state that rule beside the limits, with each OS's measured range and the date it was measured. Every OS
the legs run on SHALL have a limit.

#### Scenario: The limits set on 2026-12-25
- **WHEN** the slowest passing legs of the two weeks before 2026-12-25 took 17.3 minutes on Linux, 29.6 on macOS and
  26.9 on a Windows shard
- **THEN** the Linux leg's limit is 30 minutes, and the macOS leg's and each Windows shard's is 45

#### Scenario: A leg on an OS with no limit
- **WHEN** the legs' matrix runs an OS that the limits don't name
- **THEN** the full check fails, naming the OS and saying to give it a limit by the rule

#### Scenario: A leg slower than usual but within its limit
- **WHEN** a macOS leg takes 37 minutes on a slow runner and passes its tests
- **THEN** the leg passes

### Requirement: `check` reports each leg's time against its limit
When the legs ran, `check` SHALL list each leg that got a runner in its step summary, with the leg's time, its limit
and the share of the limit it used. Each leg that used more than 2/3 of its limit SHALL also get a warning annotation,
naming the leg, its time and its limit, and saying to raise the limit or shard the leg by the rule. The report SHALL
NOT change whether `check` passes, including when it can't read the legs.

#### Scenario: Every leg well within its limit
- **WHEN** the Linux leg takes 13 minutes, the macOS leg 28 and the Windows shards 22 and 20
- **THEN** `check`'s summary lists the four legs with their times and limits, and no warning is added

#### Scenario: A leg over 2/3 of its limit
- **WHEN** the macOS leg takes 31.2 minutes against its limit of 45, and every leg passes
- **THEN** `check` passes, with a warning that `check (macos-latest, Python 3.15)` took 31.2 of 45 minutes (69%), and
  that the rule says to raise its limit or shard it

#### Scenario: A leg cancelled at its limit
- **WHEN** a leg runs until its limit and is cancelled
- **THEN** `check` fails as it does for any cancelled leg, and its summary and a warning show that the leg used all
  of its limit

#### Scenario: A leg that never got a runner
- **WHEN** a leg is cancelled without ever getting a runner
- **THEN** the report leaves it out of the times, and `check` names it as runner capacity, as before

#### Scenario: The legs' times can't be read
- **WHEN** the report can't read the run's jobs from GitHub
- **THEN** it adds a warning saying the leg times weren't read and why, and `check` decides as it would without the
  report
