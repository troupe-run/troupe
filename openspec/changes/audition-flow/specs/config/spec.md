## MODIFIED Requirements

### Requirement: An audition records one change, like any other
`troupe init --audition` SHALL record exactly one `Config.Changed` defining the example actors and the example flow,
with lineage like any config change, checked against the actor and flow schemas, the effects rules, the flow rules and
each runner's options schema before it is recorded. Plain `troupe init` SHALL record no config event.

#### Scenario: One change for the actor
- **WHEN** a person runs `troupe init --audition`
- **THEN** the config stream holds one `Config.Changed`, whose entries set `actors.lead`'s and `actors.reviewer`'s
  runner, options, effects, `expect`, approvers and, for Claude Code, character, and `flows.review.steps`
- **AND** its lineage names who ran it, via `cli`, with a command cause whose id is its change id

#### Scenario: Plain init records nothing
- **WHEN** a person runs `troupe init`
- **THEN** the config stream holds no event

#### Scenario: The audition's config is valid
- **WHEN** the example actors and flow for each runner troupe has are checked against the actor and flow schemas, the
  effects rules, the flow rules and that runner's published options schema
- **THEN** they are valid

### Requirement: The scripted audition runs offline and checks its effect
The scripted example actor SHALL have `runner: scripted`, an inline script that writes one file and reports success,
`effects` with `write` naming that file, and an `expect` naming it too. It SHALL have no character and leave
`workspace` unset.

#### Scenario: The scripted actor offline
- **WHEN** a person runs `troupe init --audition --runner scripted`, commits, allows the local stage and runs
  `troupe perform lead`, with no network
- **THEN** the run ends `succeeded`, with its effect check passed on the file the script wrote and its audit passed

#### Scenario: No character for a runner that doesn't read one
- **WHEN** a person runs `troupe init --audition --runner scripted`
- **THEN** no `.troupe/actors/lead.md` or `.troupe/actors/reviewer.md` is written

### Requirement: Every audition's actor waits for a person
Every example actor that `troupe init --audition` defines, for each runner, SHALL set `approvers` to `["director"]`,
so performing it alone waits at a gate for whoever runs troupe.

#### Scenario: The audition's approvers
- **WHEN** a person runs `troupe init --audition` with any `--runner`
- **THEN** config's `actors.lead` and `actors.reviewer` each have approvers `director`, and `.troupe/actors/lead.yaml`
  and `.troupe/actors/reviewer.yaml` each hold `approvers`

## ADDED Requirements

### Requirement: The audition defines a review flow
`troupe init --audition` SHALL define the flow `review` with two steps: `lead`, whose step sets approvers
`["troupe", "director"]`, then `reviewer`, whose step sets approvers `["director"]` and a direction asking it to review
the work before it. So the flow's first step runs unattended and its last waits for the person.

#### Scenario: The flow's file
- **WHEN** a person runs `troupe init --audition` with any `--runner`
- **THEN** `.troupe/flows/review.yaml` holds the steps `lead` with approvers `troupe, director`, then `reviewer` with
  approvers `director` and a non-empty direction

#### Scenario: The flow stops at the reviewer's gate
- **WHEN** a person runs `troupe init --audition --runner scripted`, commits, allows the local stage and runs
  `troupe perform review`, with no network
- **THEN** `lead`'s run succeeds and troupe approves its gate, `reviewer`'s run succeeds and waits at its gate for
  `director`, and perform exits 4

### Requirement: Each runner's audition has a reviewer like its lead
For every runner troupe has except `scripted`, the example actor `reviewer` SHALL have the same runner, runtime, model,
options, effects and `expect` as that runner's `lead`, and a short character of its own that asks it to review the
work before it, fix what's wrong, and say what it checked.

#### Scenario: The Claude Code reviewer
- **WHEN** a person runs `troupe init --audition`
- **THEN** `.troupe/actors/reviewer.yaml` holds what `.troupe/actors/lead.yaml` holds but its character file, and
  `.troupe/actors/reviewer.md` holds non-empty text other than `lead.md`'s

#### Scenario: Every runner's reviewer
- **WHEN** the example actors for each runner troupe has other than `scripted` are compared
- **THEN** `reviewer`'s values are `lead`'s, but for its character

### Requirement: The scripted reviewer rewrites the lead's file
The scripted example `reviewer` SHALL have `runner: scripted`, an inline script that rewrites the file the scripted
`lead` writes, with different content, and reports success, `effects` with `write` naming that file, and an `expect`
naming it too. It SHALL have no character and leave `workspace` unset.

#### Scenario: Both steps change the file
- **WHEN** a person performs the scripted audition's flow `review`
- **THEN** `troupe status` on the performance shows `lead`'s run adding one file and `reviewer`'s run modifying it,
  and `troupe diff` on the performance adds that file with `reviewer`'s content
