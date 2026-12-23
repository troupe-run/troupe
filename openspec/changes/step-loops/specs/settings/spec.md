## ADDED Requirements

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
