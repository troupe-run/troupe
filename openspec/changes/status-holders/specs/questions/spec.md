## MODIFIED Requirements

### Requirement: Status lists open questions first
`troupe status` without a run SHALL list every open question that can be answered here, whatever the limit on runs
listed, before the runs, each as `<performance> <performed> step <k>/<n> asks <role>: "<headline>"`, in the order
status-and-logs gives what's the reader's and what isn't. A question whose performance's home is elsewhere SHALL NOT
be listed.

#### Scenario: The issue's status
- **WHEN** performance 01JD6… of the flow review asks "Ship the writer's change to reviewers?" at step 1 of 2,
  config declares no people, and a person runs `troupe status`
- **THEN** it lists `01JD6  review  step 1/2 asks director: "Ship the writer's change to reviewers?"` first, before
  any open cue or run

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` while a flow asks at step 1
- **THEN** its `questions` list holds the performance, the run, the step, the role, its holders, whether it's yours,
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
