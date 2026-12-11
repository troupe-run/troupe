## ADDED Requirements

### Requirement: The setting runner_env lists the variables actors pass through
The setting `runner_env` SHALL be read through the settings seam with its source, from `TROUPE_SETTING_RUNNER_ENV`:
names separated by commas, spaces around each ignored. Unset or empty, it SHALL be absent. An empty item, a malformed
name or a name given twice, ignoring case, SHALL fail with `settings.invalid-value`, naming the variable and a malformed
item by its place in it, never its text, in every command that starts an actor run, even when a nearer layer sets the list.

#### Scenario: Set from the environment
- **WHEN** `TROUPE_SETTING_RUNNER_ENV` is `AWS_PROFILE, VIRTUAL_ENV`
- **THEN** `runner_env` is `["AWS_PROFILE", "VIRTUAL_ENV"]`, and its source is `env`

#### Scenario: Unset
- **WHEN** `TROUPE_SETTING_RUNNER_ENV` is the empty string
- **THEN** `runner_env` is absent, and its source is `default`

#### Scenario: A malformed item behind a nearer layer
- **WHEN** `TROUPE_SETTING_RUNNER_ENV` is `AWS_PROFILE,,VIRTUAL-ENV`, and an actor that sets its own `env` is performed
- **THEN** the performance fails with `settings.invalid-value`, naming the variable
- **AND** nothing is recorded
