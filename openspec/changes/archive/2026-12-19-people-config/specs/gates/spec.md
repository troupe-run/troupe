## RENAMED Requirements

- FROM: `### Requirement: Whoever runs troupe holds director`
- TO: `### Requirement: For now, any person can answer for director`

## MODIFIED Requirements

### Requirement: For now, any person can answer for director
Until troupe checks who answers for a role, any person whose identity resolves in the theatre SHALL be able to answer
a cue for `director`, whether or not config says they hold it. An answer from an identity whose kind is `agent` SHALL
be refused with `gate.not-a-holder`, naming `director` and saying that, for now, only a person can answer for a role,
and nothing SHALL be recorded.

#### Scenario: Another person on the same clone
- **WHEN** ada performs a run with approvers `[director]`, and bob approves its cue on the same clone
- **THEN** the approval names bob, in role `director`

#### Scenario: A person config doesn't list as holding director
- **WHEN** config lists only `sam`, holding `director`, and bob approves a cue for `director`
- **THEN** the approval names bob, in role `director`

#### Scenario: An agent identity
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe approve <run>` is run
- **THEN** it is refused with `gate.not-a-holder`, saying only a person can answer for a role for now, and the cue
  stays open
