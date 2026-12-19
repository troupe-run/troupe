## ADDED Requirements

### Requirement: Run start's ask carries the declared roles
When run start's `pausing` offers `ask`, its `to` input's schema SHALL list exactly the roles the performance's config
declares, by name, as the values `to` may take, and the tool's description SHALL list each of them with its
description. Nothing else SHALL say which roles an agent may ask.

#### Scenario: ask with two roles declared
- **WHEN** config declares `qa` with "Checks behaviour before release", and troupe starts a run of an actor that lists
  `ask` on a runner that accepted `resume`
- **THEN** run start's `ask` has a `to` input whose schema allows `director` and `qa` and nothing else, and a
  description listing `director` with its description and `qa: Checks behaviour before release`

#### Scenario: Only director declared
- **WHEN** config declares no roles, and troupe starts a run that offers `ask`
- **THEN** run start's `ask` has a `to` input whose schema allows `director` alone

## MODIFIED Requirements

### Requirement: The host re-checks an ask it's paused on
The host SHALL check a paused result naming `ask` as the SDK checks the call, with the roles the run's start offered.
One whose question isn't valid, a `to` naming a role run start didn't offer included, SHALL be a protocol violation,
since a runner pauses only on a call it found valid.

#### Scenario: A runner that paused on a headline alone
- **WHEN** a runner sends a paused result naming `ask` whose input has a headline, an answer and a recommendation,
  and no synopsis or detail
- **THEN** the host treats it as a protocol violation

#### Scenario: A runner that paused on a role it wasn't offered
- **WHEN** run start's `ask` offered `director` and `qa`, and the runner sends a paused result naming `ask` with
  `to: reviewer`
- **THEN** the host treats it as a protocol violation
