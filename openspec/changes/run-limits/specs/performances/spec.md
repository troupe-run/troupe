## ADDED Requirements

### Requirement: A performance's start records perform's timeout
When perform is given `--timeout`, the performance's start SHALL record it, and every actor step the performance runs,
including steps run when approve or resume carries a flow on, SHALL take it as its run timeout with source `flag`.
Without it, the performance's start SHALL record no timeout.

#### Scenario: A flow carried on keeps the flag
- **WHEN** a person runs `troupe perform review --timeout 3h`, the first step's gate waits, and the director approves
- **THEN** the second step's run records its run timeout as 10800 seconds with source `flag`

#### Scenario: No flag
- **WHEN** a person performs `tester` without `--timeout`
- **THEN** the performance's start holds no timeout
