# Spec Delta

## MODIFIED Requirements

### Requirement: Answering carries the performance on
Once an answer is accepted, `troupe answer` SHALL record it with the ask run's end, whose output is the answer, its
reason, who answered and in which role, then run the remaining steps in the foreground, with config as it was at the
performance's start. It SHALL send perform's updates, print as `perform` does and exit as `perform` does (0, 1, 4 or
130). When the ask was the last step, the performance SHALL end, landing any work that waits to be kept at the end.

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
- **WHEN** a flow of writer then ask has writer's work approved to keep at the end, and the question is answered
- **THEN** writer's work lands, the performance ends `completed`, and answer exits 0

### Requirement: Status lists open questions first
`troupe status` without a run SHALL list every open question that can be answered here, whatever the limit on runs
listed, before the runs, each as `<performance> <performed> step <step> asks <role>: "<headline>"`, in the order
status-and-logs gives what's the reader's and what isn't. A question whose performance's home is elsewhere SHALL NOT
be listed.

#### Scenario: The issue's status
- **WHEN** performance 01JD6… of the flow review asks "Ship the writer's change to reviewers?" at its step `confirm`,
  config declares no people, and a person runs `troupe status`
- **THEN** it lists `01JD6  review  step confirm asks director: "Ship the writer's change to reviewers?"` first, before
  any open cue or run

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
- **WHEN** ada holds `qa`, a run waits at its gate for `qa`, a flow asks `director`, and ada runs `troupe status`
- **THEN** the cue for `qa` is listed before the question for `director`

### Requirement: A performance waiting on a question says so
A performance waiting on a question SHALL be in state `waiting`, its status line saying `step <step> (ask): waiting for
an answer from <role>` (no brackets when the step's id is `ask`), and its summary's cue SHALL name the step's id, the tool `ask`, the kind `answer`, the role and the
headline.

#### Scenario: A waiting performance's line
- **WHEN** performance 01JD6… of the flow review asks director at its step `confirm`, and a person runs `troupe
  status`
- **THEN** its line ends `review  step confirm (ask): waiting for an answer from director`
