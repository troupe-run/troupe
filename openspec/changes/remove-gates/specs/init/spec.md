## MODIFIED Requirements

### Requirement: An audition defines working example actors and a flow
`troupe init --audition` SHALL make the theatre as `troupe init` does, and SHALL define the example actors `lead` and
`reviewer` and the flow `review` in the same command. On success it SHALL print the actors, their runner, the flow's
steps, the files written, and the next steps. When the actors have characters, it SHALL say to change them by editing
their `.md` files in `.troupe/actors/`.

#### Scenario: An audition with the default runner
- **WHEN** a person runs `troupe init --audition` in a fresh git repository
- **THEN** `lead`'s and `reviewer`'s files in `.troupe/actors/` name the runner `claude-code` and hold their
  characters, and `.troupe/flows/review.yaml` holds the flow
- **AND** standard output names `lead`, `reviewer`, `claude-code`, the flow `review` as `lead`, then `reviewer`, then
  `approve`, and every file

#### Scenario: Config shows the actor
- **WHEN** a person runs `troupe init --audition` and then `troupe config get actors.lead.runner`
- **THEN** it prints `claude-code`

#### Scenario: The character is changed by editing its file
- **WHEN** a person runs `troupe init --audition`, writes text of their own into the `.troupe/actors/lead.md` it
  names, then runs `troupe perform lead --rehearse`
- **THEN** the rehearsal isn't refused, and `troupe config get actors.lead.character` prints the file's text

#### Scenario: The flow can be rehearsed once the theatre is committed
- **WHEN** a person runs `troupe init --audition --runner scripted`, commits `.troupe`, then
  `troupe perform review --rehearse`
- **THEN** the rehearsal shows the three steps with their exits, `approve`'s `keep` going to `land` and `throw-away`
  to `discard`, shows no approvers, and records nothing

## ADDED Requirements

### Requirement: Init prints the next steps for its audition and its one wait
After an audition, `troupe init` SHALL print, in order: committing `.troupe/`, allowing the local stage when policy
doesn't already allow it, and `troupe perform review` with an example `--direction`. For Claude Code it SHALL say that
Claude Code must be installed and logged in. The allow step SHALL say to add its line to the shell profile once, naming
the profile for the platform, so that it applies to every theatre the person runs.

#### Scenario: Next steps when policy doesn't allow the local stage
- **WHEN** a person runs `troupe init --audition` with `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE` unset
- **THEN** standard output shows a `git add .troupe` and `git commit` step, then the step that sets
  `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE=true`, then `troupe perform review --direction "..."`

#### Scenario: Next steps when policy already allows it
- **WHEN** a person runs `troupe init --audition` with `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE=true`
- **THEN** standard output shows the commit step and the perform step, and no policy step

#### Scenario: The allow step says to set it once, in the shell profile
- **WHEN** a person on Linux or macOS runs `troupe init --audition` with `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE`
  unset
- **THEN** the allow step's note names `~/.zshrc` and `~/.bashrc`, says to add the line once, and that it then applies
  to every theatre
- **AND** it doesn't say to set it in each shell

#### Scenario: The allow step on Windows names the PowerShell profile
- **WHEN** a person on Windows runs `troupe init --audition` with `TROUPE_POLICY_ALLOW_UNENFORCED_LOCAL_STAGE` unset
- **THEN** the allow step's line is the `$env:` form, and its note names the PowerShell profile (`$PROFILE`)

#### Scenario: The printed steps work in an empty repository
- **WHEN** a person runs `troupe init --audition --runner scripted` in an empty git repository, then each printed
  step in order, offline
- **THEN** the `troupe perform review` it printed runs `lead` then `reviewer`, both `succeeded`, with no wait between
  them, waits at `approve` for `director`, and exits 4
- **AND** `troupe answer` on the performance with `keep` then lands the flow's work in the theatre and exits 0

#### Scenario: The printed steps work with Claude Code
- **WHEN** a person with Claude Code installed and logged in runs `troupe init --audition` in an empty git
  repository, then each printed step in order
- **THEN** the `troupe perform review` it printed runs both steps, waits at `approve` for `director`, and exits 4

#### Scenario: The perform step names the approval step
- **WHEN** a person runs `troupe init --audition`
- **THEN** the perform step's note says `lead` runs first and its work goes on to `reviewer`, that the flow then waits
  at `approve` for the person, names `troupe diff` and `troupe answer` with `keep` and `throw-away`, and names neither
  `troupe approve` nor `troupe reject`
- **AND** it says `troupe perform lead` runs `lead` alone and lands its work at once

#### Scenario: The note follows the flow in the result
- **WHEN** an `init` result's flow has no ask step, only actor steps
- **THEN** the note says the flow's work lands when its last step ends, and names no answer

## REMOVED Requirements

### Requirement: Init prints the next steps for its audition
**Reason**: Its notes named the gates and `troupe approve`, which go (#898). Replaced by "Init prints the next steps
for its audition and its one wait", which keeps every step and names the `approve` step and `troupe answer`.
**Migration**: None needed: init prints the new steps.
