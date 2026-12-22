# Spec Delta

## MODIFIED Requirements

### Requirement: The audition defines a review flow
`troupe init --audition` SHALL define the flow `review` with `start: lead` and two steps: `lead`, performed by `lead`,
whose `next` is `reviewer`, then `reviewer`, performed by `reviewer`, with a direction asking it to review the work
before it and no `next`. Neither step sets approvers, so each step's gate is its actor's, `director`: until approvals
move onto a step's exits, the flow waits for the person after each step.

#### Scenario: The flow's file
- **WHEN** a person runs `troupe init --audition` with any `--runner`
- **THEN** `.troupe/flows/review.yaml` holds `start: lead`, the step `lead` with performer `lead` and `next:
  reviewer`, and the step `reviewer` with performer `reviewer`, a non-empty direction and no `next`, and neither step
  sets approvers

#### Scenario: The flow stops at the reviewer's gate
- **WHEN** a person performs the scripted audition's flow `review` offline, after committing and allowing the
  local stage, and approves the performance once `lead`'s run waits at its gate for `director`
- **THEN** perform exits 4 at `lead`'s gate, and after the approval `reviewer`'s run succeeds on `lead`'s work and
  waits at its gate for `director`
