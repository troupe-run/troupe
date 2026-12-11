# policy Specification

## Purpose

Capability: `cap:policy`

Gives troupe one seam through which every policy setting is read, each with a named default and a known source, so
policy can grow levels and combinators later without anything else reading policy its own way.

## Requirements

### Requirement: Policy is read through one seam
Every policy setting SHALL be read only through troupe's policy seam, which SHALL return the setting's value together
with the source it came from. Each setting SHALL have its default in one named place.

#### Scenario: The default and its source
- **WHEN** `allow_unenforced_local_stage` is read and no source sets it
- **THEN** its value is false, and its source is `default`

### Requirement: The environment is a policy source
A policy setting SHALL be settable from the environment variable `TROUPE_POLICY_` followed by the setting's name in
capitals. A boolean setting SHALL accept exactly `true` or `false`. An unset or empty variable SHALL count as absent.

#### Scenario: Set from the environment
- **WHEN** `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE` is `true`
- **THEN** `allow_unenforced_local_stage` is true, and its source is `env`

#### Scenario: Empty counts as unset
- **WHEN** `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE` is the empty string
- **THEN** `allow_unenforced_local_stage` is false, and its source is `default`

### Requirement: A malformed policy value is an error
A policy value that is present but isn't one the setting accepts SHALL fail the command with `policy.invalid-value`,
naming the variable, the value and the accepted values. It SHALL NOT fall through to the default.

#### Scenario: A typo
- **WHEN** `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE` is `yes`
- **THEN** the command fails with `policy.invalid-value`, naming the variable, `yes`, `true` and `false`
- **AND** nothing runs and nothing is recorded

### Requirement: Policy never comes from a request
No command or query request SHALL carry a policy value. Policy SHALL be read from the sources of the session that
called the core.

#### Scenario: A request can't allow an unenforced run
- **WHEN** a `perform` request is checked against its schema
- **THEN** the schema has no field that sets a policy value

### Requirement: Policy decides whether actors may compact
The policy setting `compaction` SHALL take `actors` (the default: each actor's `onContextFull` decides), `all` (every
actor compacts unless its own `onContextFull` is `fail`), or `none` (no actor compacts). It SHALL be read through
the policy seam with its source, from `TROUPE_POLICY_COMPACTION`.

#### Scenario: The default
- **WHEN** `compaction` is read and no source sets it
- **THEN** its value is `actors`, and its source is `default`

#### Scenario: Set from the environment
- **WHEN** `TROUPE_POLICY_COMPACTION` is `all`
- **THEN** `compaction` is `all`, and its source is `env`

#### Scenario: A value that isn't one of the three
- **WHEN** `TROUPE_POLICY_COMPACTION` is `yes`
- **THEN** the command fails with `policy.invalid-value`, naming the variable, `yes`, `actors`, `all` and `none`
- **AND** nothing runs and nothing is recorded

### Requirement: Policy bounds the variables an actor may pass through
The policy settings `runner_env_allowed` and `runner_env_forbidden` SHALL be read through the policy seam with their
sources, from `TROUPE_POLICY_RUNNER_ENV_ALLOWED` and `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN`: names or `*`-ended
prefixes, comma-separated. Unset or empty, the first allows every name, the second forbids none. A name is allowed
when it matches the first and not the second, ignoring case.

#### Scenario: The default allows any well-formed name
- **WHEN** neither policy variable is set, and an actor whose `env` is `["GITHUB_TOKEN"]` is performed
- **THEN** the run passes `GITHUB_TOKEN`, and both settings' source is `default`

### Requirement: A malformed pass-through policy item is named by its place
A malformed item in `TROUPE_POLICY_RUNNER_ENV_ALLOWED` or `TROUPE_POLICY_RUNNER_ENV_FORBIDDEN` SHALL fail with
`policy.invalid-value`, naming the variable and the item's place in it, never the item's text, since it may be a
value pasted by mistake.

#### Scenario: A malformed pattern
- **WHEN** `TROUPE_POLICY_RUNNER_ENV_ALLOWED` is `AWS_*_KEY`
- **THEN** the command fails with `policy.invalid-value`, naming the variable and `<item 1>`, and not `AWS_*_KEY`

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

### Requirement: Policy says whether a variable may pass unmasked
The policy setting `allow_unmasked_runner_env` SHALL be read through the policy seam, from
`TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV`: exactly `true` or `false`, unset or empty meaning `true`; anything else
SHALL fail with `policy.invalid-value`.

#### Scenario: A malformed value
- **WHEN** `TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV` is `no`
- **THEN** the command fails with `policy.invalid-value`, naming the variable

### Requirement: A list policy forbids to pass unmasked is refused
When `allow_unmasked_runner_env` is `false`, `perform` and resume SHALL refuse a pass-through list naming a variable
with `mask: false` with `policy.runner-env-unmasked`, naming the layer's path, the name and the variable, before
anything is recorded. They SHALL NOT pass the variable masked instead.

#### Scenario: Unmasked allowed by default
- **WHEN** `TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV` isn't set, and an actor whose `env` is
  `[{"name": "CI", "mask": false}]` is performed with `CI` set to `1`
- **THEN** the run passes `CI` with the value `1`

#### Scenario: Policy forbids mask: false
- **WHEN** `TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV` is `false`, and the theatre's `env` is
  `[{"name": "CI", "mask": false}]`
- **THEN** the performance fails with `policy.runner-env-unmasked`, naming `theatre.env`, `CI` and
  `TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV`
- **AND** nothing is recorded and no runner starts

#### Scenario: A masked list under that policy
- **WHEN** `TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV` is `false`, and an actor whose `env` is `["VIRTUAL_ENV"]` is
  performed
- **THEN** the run passes `VIRTUAL_ENV`, masked
