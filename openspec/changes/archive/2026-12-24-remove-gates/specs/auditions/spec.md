## MODIFIED Requirements

### Requirement: An audition records one change, like any other
`troupe init --audition` SHALL record exactly one `Config.Changed` defining the example actors and the example flow,
with lineage like any config change, checked against the actor and flow schemas, the effects rules, the flow rules and
each runner's options schema before it is recorded. Plain `troupe init` SHALL record no config event.

#### Scenario: One change for the actor
- **WHEN** a person runs `troupe init --audition`
- **THEN** the config stream holds one `Config.Changed`, whose entries set `actors.lead`'s and `actors.reviewer`'s
  runner, options, effects, `expect` and, for Claude Code, character, and `flows.review`'s `start` and `steps`
- **AND** no entry sets an actor's `approvers`
- **AND** its lineage names who ran it, via `cli`, with a command cause whose id is its change id

#### Scenario: Plain init records nothing
- **WHEN** a person runs `troupe init`
- **THEN** the config stream holds no event

#### Scenario: The audition's config is valid
- **WHEN** the example actors and flow for each runner troupe has are checked against the actor and flow schemas, the
  effects rules, the flow rules and that runner's published options schema
- **THEN** they are valid

## ADDED Requirements

### Requirement: The audition's review flow ends in an approval step
`troupe init --audition` SHALL define the flow `review`: `start: lead`, then `lead → reviewer → approve`. `approve` is
an `ask` step for `director` whose choices `keep` and `throw-away` route to the ends `land` and `discard`. No actor has
approvers, so the flow waits for the person once, at `approve`.

#### Scenario: The flow's file
- **WHEN** a person runs `troupe init --audition` with any `--runner`
- **THEN** `.troupe/flows/review.yaml` holds `start: lead`, the step `lead` with performer `lead` and `next:
  reviewer`, the step `reviewer` with performer `reviewer`, a non-empty direction and `next: approve`, and the step
  `approve` with tool `ask`, `to: director`, the headline "Keep the flow's work?", a detail naming the diff, and the
  choices `keep` (consequence "applied to your files, unstaged") and `throw-away` (consequence "worktrees removed,
  your files unchanged")
- **AND** `approve`'s `next` routes `keep` to `land` and `throw-away` to `discard`

#### Scenario: The flow waits once, at approve
- **WHEN** a person performs the scripted audition's flow `review` offline, after committing and allowing the local
  stage
- **THEN** `lead`'s run and then `reviewer`'s run succeed with no wait between them, and perform exits 4 with the
  performance waiting at `approve` for `director`

#### Scenario: Keeping the work lands it
- **WHEN** the scripted audition's flow waits at `approve`, and the person runs `troupe answer <performance> keep`
- **THEN** the flow's work lands through the landing check: the file both steps changed is beside the person's files,
  unstaged, and the performance ends `completed`
- **AND** the landing's approvals list `approve`'s exit `keep` by the person in role `director`, and troupe's outcome
  `clean`

#### Scenario: Throwing the work away
- **WHEN** the scripted audition's flow waits at `approve`, and the person answers `throw-away`
- **THEN** the performance ends `rejected`, its worktrees are gone, and the person's files are unchanged

#### Scenario: Performing lead alone lands at once
- **WHEN** a person performs the scripted audition's actor `lead` alone, after committing and allowing the local stage
- **THEN** its run succeeds, its work lands through the landing check with no wait, and perform exits 0

## REMOVED Requirements

### Requirement: Every audition's actor waits for a person
**Reason**: Gates go (#898, owner's decisions on #881, Q1 b1): an actor has no approvers, and an actor that sets them
is refused. The audition's wait is its flow's `approve` step.
**Migration**: None needed in the audition, which writes no approvers. A theatre made by an older `troupe init
--audition` unsets them: `troupe config unset actors.lead.approvers` and `troupe config unset
actors.reviewer.approvers`.

### Requirement: The audition defines a review flow
**Reason**: Its two-step flow waited at each actor's gate (#898 removes gates). Replaced by "The audition's review flow
ends in an approval step".
**Migration**: None needed: `troupe init --audition` writes the new flow. An older audition's theatre adds the
`approve` step by hand, or runs `troupe init --audition` in a new repository to see it.
