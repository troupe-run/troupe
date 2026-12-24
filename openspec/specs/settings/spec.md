# settings Specification

## Purpose
Capability: `cap:settings`

Gives troupe one seam through which every setting that isn't policy is read, each with a named default and a known
source, so settings can gain project, user and house levels later without anything else reading a setting its own way.

## Requirements

### Requirement: Settings are read through one seam
Every setting that isn't a policy setting SHALL be read only through troupe's settings seam, which SHALL return the
setting's value together with the source it came from. Each setting SHALL have its default in one named place.

#### Scenario: The default and its source
- **WHEN** `mark_merges_resolved` is read and no source sets it
- **THEN** its value is false, and its source is `default`

### Requirement: The environment is a settings source
A setting SHALL be settable from the environment variable `TROUPE_SETTING_` followed by the setting's name in
capitals. A boolean setting SHALL accept exactly `true` or `false`. An unset or empty variable SHALL count as absent.
Settings SHALL be read from the sources of the session that called the core, never from a request.

#### Scenario: Set from the environment
- **WHEN** `TROUPE_SETTING_MARK_MERGES_RESOLVED` is `true`
- **THEN** `mark_merges_resolved` is true, and its source is `env`

#### Scenario: Empty counts as unset
- **WHEN** `TROUPE_SETTING_MARK_MERGES_RESOLVED` is the empty string
- **THEN** `mark_merges_resolved` is false, and its source is `default`

#### Scenario: A request can't set one
- **WHEN** a `sync` request is checked against its schema
- **THEN** the schema has no field that sets a setting

### Requirement: A malformed setting is an error
A setting's value that is present but isn't one the setting accepts SHALL fail the command with
`settings.invalid-value`, naming the variable, the value and the accepted values. It SHALL NOT fall through to the
default.

#### Scenario: A typo
- **WHEN** `TROUPE_SETTING_MARK_MERGES_RESOLVED` is `yes` and a person runs `troupe sync`
- **THEN** the command fails with `settings.invalid-value`, naming the variable, `yes`, `true` and `false`
- **AND** nothing is written and git's index is unchanged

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

### Requirement: The setting step_visits sets every step's visit limit
The setting `step_visits` SHALL be read through the settings seam with its source, from `TROUPE_SETTING_STEP_VISITS`:
a whole number from 1, written in decimal digits. Unset or empty, it SHALL be its default, 10, with source `default`.
Any other value SHALL fail with `settings.invalid-value`, naming the variable, its value and the accepted form, in
every command that starts or rehearses a flow, even when every step sets a lower `visits`.

#### Scenario: Set from the environment
- **WHEN** `TROUPE_SETTING_STEP_VISITS` is `4`
- **THEN** `step_visits` is 4, and its source is `env`

#### Scenario: Unset
- **WHEN** `TROUPE_SETTING_STEP_VISITS` is the empty string
- **THEN** `step_visits` is 10, and its source is `default`

#### Scenario: Not a whole number from 1
- **WHEN** `TROUPE_SETTING_STEP_VISITS` is `0`, and a person performs a flow whose steps all set `visits: 2`
- **THEN** perform fails with `settings.invalid-value`, naming the variable, `0` and a whole number from 1
- **AND** nothing is recorded
