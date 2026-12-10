## ADDED Requirements

### Requirement: The environment sets run limits
Each settable run limit SHALL be settable from the environment as `TROUPE_SETTING_RUN_` followed by its `runs` field
in capitals with its words split by underscores, such as `TROUPE_SETTING_RUN_TIMEOUT` and
`TROUPE_SETTING_RUN_TRANSCRIPT_MAX`, in the form that field takes. An unset or empty variable SHALL count as absent.
A malformed one SHALL fail with `settings.invalid-value`, even when a nearer layer sets that limit.

#### Scenario: A run timeout from the environment
- **WHEN** `TROUPE_SETTING_RUN_TIMEOUT` is `2h` and no config layer sets `runs.timeout`
- **THEN** the run's timeout is 7200 seconds, with source `env`

#### Scenario: A malformed variable a nearer layer would have beaten
- **WHEN** `TROUPE_SETTING_RUN_TIMEOUT` is `two hours` and the actor sets `runs.timeout`
- **THEN** perform fails with `settings.invalid-value`, naming the variable, the value and the duration form
- **AND** nothing is recorded

#### Scenario: Still never from a request
- **WHEN** a `perform` request is checked against its schema
- **THEN** its only limit is `timeout`, a parameter of the command, and it has no field that sets a setting
