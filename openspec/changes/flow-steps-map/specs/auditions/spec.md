# Spec Delta

## MODIFIED Requirements

### Requirement: Every audition's actor waits for a person
Every example actor that `troupe init --audition` defines, for each runner, SHALL have approvers that end in
`director`: `reviewer`'s SHALL be `["director"]`, so performing it alone waits at a gate for whoever runs troupe, and
`lead`'s `["troupe", "director"]`, so its clean work goes on unattended in the review flow and a conflict waits for the
person.

#### Scenario: The audition's approvers
- **WHEN** a person runs `troupe init --audition` with any `--runner`
- **THEN** config's `actors.lead` has approvers `troupe, director` and `actors.reviewer` has approvers `director`, and
  `.troupe/actors/lead.yaml` and `.troupe/actors/reviewer.yaml` each hold `approvers`

### Requirement: The audition defines a review flow
`troupe init --audition` SHALL define the flow `review` with `start: lead` and two steps: `lead`, performed by `lead`,
whose `next` is `reviewer`, then `reviewer`, performed by `reviewer`, with a direction asking it to review the work
before it and no `next`. So the flow's first step runs unattended and its last waits for the person.

#### Scenario: The flow's file
- **WHEN** a person runs `troupe init --audition` with any `--runner`
- **THEN** `.troupe/flows/review.yaml` holds `start: lead`, the step `lead` with performer `lead` and `next:
  reviewer`, and the step `reviewer` with performer `reviewer`, a non-empty direction and no `next`, and neither step
  sets approvers

#### Scenario: The flow stops at the reviewer's gate
- **WHEN** a person performs the scripted audition's flow `review` offline, after committing and allowing the
  local stage
- **THEN** `lead`'s run succeeds and troupe approves its gate, `reviewer`'s run succeeds and waits at its gate for
  `director`, and perform exits 4
