# Spec Delta

## MODIFIED Requirements

### Requirement: Each run limit resolves through the layers on its own
Each settable run limit SHALL take the value of the first layer that sets it: perform's `--timeout` (run timeout
only), the flow step's `runs` (and, for the run timeout, the step's `timeout`), the actor's `runs`, the theatre's `runs`, the environment, else troupe's built-in
default. Each limit SHALL resolve independently of the others. Only an absent value SHALL fall through.

#### Scenario: The actor's timeout beats the theatre's
- **WHEN** the theatre sets `runs.timeout` to `2h` and the actor sets `runs.timeout` to `3h`, and the actor is
  performed
- **THEN** its run's timeout is 10800 seconds, with source `actor`

#### Scenario: The theatre's value beats the environment's
- **WHEN** `TROUPE_SETTING_RUN_TIMEOUT` is `30m` and the theatre sets `runs.timeout` to `2h`
- **THEN** the run's timeout is 7200 seconds, with source `theatre`

#### Scenario: The flag beats every layer
- **WHEN** a flow step sets `timeout` to `2h` and the person runs `troupe perform <flow> --timeout 4h`
- **THEN** that step's run's timeout is 14400 seconds, with source `flag`

#### Scenario: Limits resolve one by one
- **WHEN** the actor sets only `runs.timeout` and the theatre sets only `runs.transcriptMax` to `2GiB`
- **THEN** the run's timeout has source `actor`, its transcript limit is 2147483648 bytes with source `theatre`,
  and its start timeout is the default with source `default`

#### Scenario: Nothing set
- **WHEN** no layer sets any run limit
- **THEN** every limit equals troupe's built-in default, with source `default`
