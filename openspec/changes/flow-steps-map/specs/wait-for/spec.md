# Spec Delta

## MODIFIED Requirements

### Requirement: Status and logs show the last check without asking the source
`troupe status` SHALL show a performance waiting for a transition as `step <step> (wait-for): waiting for PR #<n> to
<transition phrase> (<status>, checked <time>)`, or `(not checked yet)` when no check has answered, and `step <step>:
<actor> called wait-for: …` for a mid-step wait, from the record alone. `troupe logs` SHALL show each observation in
order among the run's events. Neither SHALL start a source.

#### Scenario: Status after a check
- **WHEN** a person runs `troupe status` at 11:00 after resume found PR 12 open at 10:42
- **THEN** the line says `step merged (wait-for): waiting for PR #12 to merge (open, checked 10:42)`, and no source is
  started

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` for the same performance
- **THEN** its cue names the step `merged`, `wait-for`, the kind `event`, the source, PR 12 and its repository, `merged`, and
  the last state, open, with when it was seen

#### Scenario: Logs of an agent's wait-for
- **WHEN** a person runs `troupe logs` on an agent's run whose wait-for was checked at the call, refused once, and
  carried on
- **THEN** it shows, among the run's events, the observation at the call, the pause, the refused resume's
  observation, the observation of the merge, the resume and the end, in that order

#### Scenario: Logs of a wait-for step
- **WHEN** a person runs `troupe logs` on a flow whose wait-for step was checked at the start, refused once, and
  carried on
- **THEN** the step's run shows its pause and its resume, then each observation, by the source's actor, in the
  order they were recorded

### Requirement: wait-for's output is typed and is the next step's brief
`wait-for`'s output SHALL be `pr`, `repo` (as the source resolved it), `transition`, `at` (when it happened, as the
host reports it, in UTC; for `blocked`, when it was seen blocked), `by` (who did it, when the host names someone)
and, for `blocked`, `reasons`. The next step's brief SHALL say it in a sentence naming the pull request, the
transition, who and when.

#### Scenario: The step after a merge
- **WHEN** wait-for saw PR 12 merged by ada at 10:31 UTC on 5 December 2026, and the step `review`, after it, starts
- **THEN** reviewer's direction says "PR #12 merged by ada at 10:31 UTC on 2026-12-05", and
  `.troupe/performance/2-merged/output.json` holds the typed output

#### Scenario: Blocked
- **WHEN** wait-for for `blocked` sees PR 12 conflicting and failing a required check at 10:42
- **THEN** its output's `reasons` are `conflict` and `failing-check`, it has no `by`, and its `at` is 10:42

### Requirement: An agent can call wait-for mid-step
An actor whose `tools` list `wait-for` SHALL be offered it mid-step, with the same inputs (`pr` a number, never a
reference). A malformed call SHALL be an error result in the same turn, and so SHALL a call naming a source troupe
doesn't know (naming the ones it knows); the agent goes on. A valid call SHALL be checked against the source as a step's start is: already
happened, the agent carries on at once with the output as the call's result; not yet, its run pauses until a resume
sees it.

#### Scenario: An agent waits for its own pull request
- **WHEN** writer, offered `wait-for`, calls it for PR 12 to merge and PR 12 is open
- **THEN** writer's run pauses, `perform` exits 4, and status shows `step write: writer called wait-for: waiting for PR
  #12 to merge (open, checked <time>)`

#### Scenario: An unknown source mid-step
- **WHEN** writer calls wait-for with `source: gitlab`
- **THEN** the call's result is an error naming the sources troupe knows, github, and writer goes on

## ADDED Requirements

### Requirement: A wait-for whose limit fails its step exits timeout
When `troupe resume` fails a wait-for step at or after its deadline, the step's run SHALL record exit `timeout`, in
the batch of its `failed` end. A wait-for that sees its transition SHALL exit `done`.

#### Scenario: Still open after the deadline
- **WHEN** a person resumes the wait-for step `merged` after its deadline and PR 12 is still open
- **THEN** `merged`'s run ends `failed` and records exit `timeout`, and the performance fails

#### Scenario: Merged before the deadline
- **WHEN** a person resumes the wait-for step `merged` and PR 12 was merged
- **THEN** `merged`'s run ends with its output and records exit `done`, and the next step starts
