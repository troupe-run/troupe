# Spec Delta

## ADDED Requirements

### Requirement: A value that may hold a secret is never in a usage error
When a command refuses a value that may hold a secret, such as an argument that should be `<name>=<value>` but has no
`=`, so a value typed after a space was read into it, the refusal SHALL be `usage.invalid-value` with no `value` in
its details. Its `argument` SHALL name the argument by its position, and no part of the value SHALL be in the error.

#### Scenario: A config value typed after a space
- **WHEN** a person runs `troupe config set runtimes.box.endpoint https://user:<canary>@example.com/v1`
- **THEN** it fails with `usage.invalid-value`, exiting 2, its details naming `config set` and `path=value 1` and
  holding no `value`, and the error holds the canary nowhere

#### Scenario: A value that can be repeated still is
- **WHEN** a person runs `troupe status --limit notanumber`
- **THEN** it fails with `usage.invalid-value`, its details holding `notanumber` as the value
