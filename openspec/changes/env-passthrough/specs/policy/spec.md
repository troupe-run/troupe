## ADDED Requirements

### Requirement: Policy bounds the variables an actor may pass through
The policy settings `runner_env_allowed` and `runner_env_forbidden` SHALL be read through the policy seam with their
sources, from `TROUPE_POLICY_RUNNER_ENV_ALLOWED` and `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN`: names or `*`-ended
prefixes, comma-separated. Unset or empty, the first allows every name, the second forbids none. A name is allowed
when it matches the first and not the second, ignoring case. A malformed item SHALL fail with `policy.invalid-value`,
naming the variable and the item.

#### Scenario: The default allows any well-formed name
- **WHEN** neither policy variable is set, and an actor whose `env` is `["GITHUB_TOKEN"]` is performed
- **THEN** the run passes `GITHUB_TOKEN`, and both settings' source is `default`

#### Scenario: A malformed pattern
- **WHEN** `TROUPE_POLICY_RUNNER_ENV_ALLOWED` is `AWS_*_KEY`
- **THEN** the command fails with `policy.invalid-value`, naming the variable and `AWS_*_KEY`

### Requirement: A pass-through name policy doesn't allow is refused
`perform`, approve and resume SHALL refuse a pass-through list from any layer naming a variable policy doesn't allow,
with `policy.runner-env-forbidden`, naming the layer's path or variable, the name, and the rule: the policy variable
and the pattern that forbids it, or that the allowed list matches none. It SHALL be refused before anything is
recorded, never dropped. Policy SHALL NOT apply to the runner table's own names.

#### Scenario: A forbidden prefix
- **WHEN** `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN` is `AWS_*`, and an actor whose `env` is `["AWS_SECRET_ACCESS_KEY"]` is
  performed
- **THEN** the performance fails with `policy.runner-env-forbidden`, naming `actors.<name>.env`,
  `AWS_SECRET_ACCESS_KEY`, `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN` and `AWS_*`
- **AND** nothing is recorded and no runner starts

#### Scenario: A name outside the allowed list
- **WHEN** `TROUPE_POLICY_RUNNER_ENV_ALLOWED` is `VIRTUAL_ENV`, and the theatre's `env` is `["GITHUB_TOKEN"]`
- **THEN** the performance fails with `policy.runner-env-forbidden`, naming `theatre.env`, `GITHUB_TOKEN` and
  `TROUPE_POLICY_RUNNER_ENV_ALLOWED`

#### Scenario: Forbidding every name
- **WHEN** `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN` is `*`, and `TROUPE_SETTING_RUNNER_ENV` is `VIRTUAL_ENV`
- **THEN** the performance fails with `policy.runner-env-forbidden`, naming `TROUPE_SETTING_RUNNER_ENV`

#### Scenario: Matching ignores case
- **WHEN** `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN` is `github_token`, and an actor's `env` is `["GITHUB_TOKEN"]`
- **THEN** the performance fails with `policy.runner-env-forbidden`

#### Scenario: Policy rechecked when a run carries on
- **WHEN** a run paused with `GITHUB_TOKEN` passed, then `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN` is set to
  `GITHUB_TOKEN`, and the run is resumed
- **THEN** resume fails with `policy.runner-env-forbidden`, and no runner starts
