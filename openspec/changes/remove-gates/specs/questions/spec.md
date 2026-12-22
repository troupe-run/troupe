## ADDED Requirements

### Requirement: The format expresses keeping or discarding work as a plain choice
Deciding whether to keep a flow's work SHALL be expressible as a question using only the format's general parts: a
`choice` whose options are the step's exits.

#### Scenario: The keep-or-discard test case
- **WHEN** a question has the headline "Keep the flow's work?", a detail of the diff's reference and the changed
  files, and a `choice` answer with the options `keep` (consequence "applied to your files, unstaged") and
  `throw-away` (consequence "worktrees removed, your files unchanged")
- **THEN** it validates against the question schema, with no field beyond the format's general parts

### Requirement: A performance that asks is in the flow decider's asking phase
While a performance's latest run is paused on an answer cue, the performance SHALL be asking. `troupe answer` is
decided as above. `troupe resume` SHALL be decided by the question's limit (spec: question-limits). Accept SHALL be
refused, its fix naming `troupe answer <performance>` and `troupe discard <performance>`.

#### Scenario: Resuming a question
- **WHEN** a flow asks at step 1 with no limit, and a person runs `troupe resume <performance>`
- **THEN** it is refused with `performance.asking`, naming `troupe question <performance>` and `troupe answer
  <performance>`

#### Scenario: Accepting a question
- **WHEN** a flow asks at step 2, and a person runs `troupe accept <performance>`
- **THEN** it is refused, and its fix names `troupe answer <performance>` and `troupe discard <performance>`

## MODIFIED Requirements

### Requirement: Status lists open questions first
`troupe status` without a run SHALL list every open question that can be answered here, whatever the limit on runs
listed, before the runs, each as `<performance> <performed> step <step> asks <role>: "<headline>"`, in the order
status-and-logs gives what's the reader's and what isn't, with the open landing conflicts among them. A question whose
performance's home is elsewhere SHALL NOT be listed.

#### Scenario: The issue's status
- **WHEN** performance 01JD6… of the flow review asks "Ship the writer's change to reviewers?" at its step `confirm`,
  config declares no people, and a person runs `troupe status`
- **THEN** it lists `01JD6  review  step confirm asks director: "Ship the writer's change to reviewers?"` first, before
  any landing conflict or run

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` while a flow asks at its step `confirm`
- **THEN** its `questions` list holds the performance, the run, the step's id, the role, its holders, whether it's yours,
  the headline and when it was asked, and the performance's state is `waiting` with an `answer` cue

#### Scenario: Nothing asked
- **WHEN** no performance asks a question
- **THEN** `troupe status` lists no questions

#### Scenario: A question whose home is elsewhere
- **WHEN** a flow asks in clone A, and a person in clone B, which pulled its events, runs `troupe status`
- **THEN** no question is listed for it

#### Scenario: Yours before a newer question
- **WHEN** ada holds `qa`, a question for `qa` was asked at 10:00 and one for `director` at 11:00, and ada runs
  `troupe status`
- **THEN** the question for `qa` is listed first, and the one for `director` after it

#### Scenario: Your cue before another's question
- **WHEN** ada holds `director`, the flow `review`'s landing conflicts, a flow asks `qa`, and ada runs `troupe status`
- **THEN** the landing conflict, `waiting for director`, is listed before the question for `qa`

### Requirement: A question is answered once, in its home, by its role's holder
Answering SHALL be decided from the performance's recorded events, and decided again while holding its claim. It SHALL
be refused with `performance.not-asking` when the performance has no open question, including one already answered;
and outside the performance's home, or while something drives it, as accept is.

#### Scenario: Answered twice
- **WHEN** a question was answered, and a person runs `troupe answer <performance> no --reason "changed my mind"`
- **THEN** it is refused with `performance.not-asking`, and nothing is recorded

#### Scenario: Two answers at once
- **WHEN** two people answer the same question at the same moment on the same clone
- **THEN** one answer is recorded, and the other is refused with `performance.not-asking`

#### Scenario: Another clone
- **WHEN** a flow asks in clone A, and a person in clone B, which pulled its events, runs `troupe answer`
- **THEN** it is refused as accept is outside the performance's home

### Requirement: Answering carries the performance on
Once an answer is accepted, `troupe answer` SHALL record it with the ask run's end: its output is the answer, its
reason, who answered and in which role, and its exit is the option chosen when the step's choices are its exits, else
`done`. It SHALL then go where that exit routes, running the steps after it in the foreground with config as at the
performance's start, or ending it, and print and exit as `perform` does (0, 1, 4 or 130). An exit that lands SHALL run the
landing check.

#### Scenario: The issue's flow
- **WHEN** `troupe perform review` asked and exited 4, and a person runs `troupe answer 01JD6 yes --reason "looks
  fine"`
- **THEN** the ask step `confirm`'s run records the answer and its end, reviewer runs and is told the answer, and answer exits as
  perform would

#### Scenario: The next step's brief
- **WHEN** the step `confirm` asked "Ship the writer's change to reviewers?" and ada answered yes with "looks fine"
- **THEN** reviewer's direction says the step before asked director that question and ada answered yes, as director,
  with "looks fine"

#### Scenario: Reading the answer's output
- **WHEN** the step after it reads `.troupe/performance/1-confirm/output.json`
- **THEN** it reads the answer as a typed value, the reason, who answered and the role, and
  `.troupe/performance/1-confirm/question.json` holds the recorded question

#### Scenario: Answering the last step
- **WHEN** the audition's flow asks at its step `approve`, after lead and reviewer changed `NOTES.md`, and a person runs
  `troupe answer <performance> keep`
- **THEN** the exit `keep` routes to `land`, the landing check applies the work, the performance ends `completed`, and
  answer exits 0

#### Scenario: An answer that discards
- **WHEN** the ask step `confirm` has `next: {keep: land, throw-away: discard}` and director answers `throw-away`
- **THEN** its run records exit `throw-away`, nothing lands, the performance ends `rejected`, its worktrees are gone,
  the person's files are unchanged, and answer exits 1

## REMOVED Requirements

### Requirement: The flow decider has an asking phase
**Reason**: Restated without gates (#898) as "A performance that asks is in the flow decider's asking phase".
**Migration**: None needed.

### Requirement: The format expresses a gate with nothing gate-specific
**Reason**: Gates are removed (#898): the test case is restated as a plain choice, "The format expresses keeping or
discarding work as a plain choice".
**Migration**: None needed.
