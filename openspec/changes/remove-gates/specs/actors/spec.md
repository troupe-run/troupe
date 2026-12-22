## ADDED Requirements

### Requirement: An actor has no approvers
An actor SHALL have no `approvers`: an approval is a flow's step whose exits are its outcomes (spec: flows). Setting
`actors.<name>.approvers` SHALL be refused with `config.invalid` at that path, before the schema runs, with a fix
that names `troupe config unset actors.<name>.approvers` and says to write a flow whose step approves, as the
audition's review flow does. Config recorded with approvers SHALL be refused the same way.

#### Scenario: Setting approvers
- **WHEN** a person runs `troupe config set 'actors.writer.approvers=["director"]'`
- **THEN** it is refused with `config.invalid` at `actors.writer.approvers`: "an actor has no approvers: an approval
  is a flow's step"
- **AND** its fix names `troupe config unset actors.writer.approvers` and `troupe init --audition`'s review flow, and
  nothing is recorded

#### Scenario: Approvers already in config
- **WHEN** `.troupe/actors/writer.yaml` holds `approvers: [director]`, recorded before this rule, and a person runs
  `troupe config set actors.writer.character=@writer.md`
- **THEN** it is refused with `config.invalid` at `actors.writer.approvers`, with the same fix, and nothing is
  recorded

#### Scenario: Performing an actor that has approvers
- **WHEN** config recorded before this rule gives `writer` approvers, and a person runs `troupe perform writer`
- **THEN** it is refused with `config.invalid` at `actors.writer.approvers`, and nothing is recorded under
  `.troupe/events/`

#### Scenario: Removing them
- **WHEN** a person runs `troupe config unset actors.writer.approvers` on config that has them
- **THEN** it is recorded, and `writer`'s actor config has no `approvers`

## REMOVED Requirements

### Requirement: An actor that works in place has no approvers
**Reason**: No actor has approvers now (owner, 2026-12-22, #881 Q1 b1), so there's nothing to forbid for an actor in
place.
**Migration**: Unset `actors.<name>.approvers`. "An actor has no approvers" refuses them on every actor.

### Requirement: An actor's approvers name troupe and declared roles
**Reason**: Gates are removed (#898): an approval is a flow's step whose exits are its outcomes, and troupe's own keep
is the landing check (spec: landing-check).
**Migration**: Unset `actors.<name>.approvers`. To approve an actor's work, perform it in a flow with an approval
step, such as an `ask` step whose choices route to `land` and `discard`.

### Requirement: An approvers list ends in a role other than troupe
**Reason**: Gates are removed (#898), so there's no approvers list to check.
**Migration**: None: an actor's approvers are refused.

### Requirement: An approvers list names one role other than troupe
**Reason**: Gates are removed (#898), so there's no approvers list to check. A step's `approvers` stay refused by
flows' rule.
**Migration**: None: an actor's approvers are refused.

### Requirement: An approver's name has a role's shape
**Reason**: Gates are removed (#898), so there's no approver name to check.
**Migration**: None: an actor's approvers are refused.
