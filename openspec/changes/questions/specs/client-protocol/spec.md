## MODIFIED Requirements

### Requirement: A run summary carries its pause
A run summary SHALL carry `pause` exactly when its run paused: its cue and when it paused. For a time cue, once it was
resumed, it SHALL carry who resumed it, when, whether it was early and the reason when one was given. For an answer
cue, it SHALL carry the question as recorded and, once answered, `answered`: who answered, when, in which role, the
answer as a typed value, their reason and whether it was the recommendation. A tool's run's ended summary SHALL carry
its output as recorded values.

#### Scenario: A wait resumed early
- **WHEN** `status --json` reports a wait run resumed with `--now --reason "the build is green"`
- **THEN** its summary's `pause` holds the cue's due instant, and its resume by that person, early, with that reason,
  and its output holds `due`, `resumed` and `early` `yes`

#### Scenario: A question answered
- **WHEN** `status --json` reports an ask run that ada answered yes with "looks fine"
- **THEN** its summary's `pause` holds the question and `answered` by ada, as director, with `yes` and "looks fine",
  and its output holds the answer, the reason, who answered and the role

## ADDED Requirements

### Requirement: Question and answer are protocol calls
`question` SHALL be a client protocol query and `answer` a client protocol call, each request naming the performance
or one of its runs. `question`'s result SHALL carry the open question as recorded, the performance, the run, the step
and its number of steps, and when it was asked.

#### Scenario: Question's messages
- **WHEN** a surface sends a question request naming a performance that asks a yes-no question
- **THEN** its result validates against the question result schema, holding the question as recorded

### Requirement: An answer request gives one form and a reason
An `answer` request SHALL hold exactly one of a `value`, `choices`, `other` or `recommended`, a required `reason`, and
`rehearse`. Its result SHALL carry the carried-on performance as perform's result does, and the core SHALL send
perform's updates while it runs.

#### Scenario: Answer's messages
- **WHEN** a surface sends an answer request naming a performance that asks a yes-no question, with the value `yes`
  and a reason
- **THEN** the core sends perform's updates for the remaining steps, and its result validates against the answer
  result schema

#### Scenario: An answer given two ways
- **WHEN** an answer request has both `value` and `choices`
- **THEN** it doesn't validate against the answer request schema

#### Scenario: An answer with no reason
- **WHEN** an answer request has a `value` and no `reason`
- **THEN** it doesn't validate against the answer request schema

### Requirement: Status and perform's updates carry an open question
The status result SHALL carry `questions`: every open question that can be answered here, newest first, each with
its performance, run, what was performed, its step and number of steps, its role, its headline and when it was asked.
A performance waiting on a question SHALL carry a cue of kind `answer` naming the step, the tool, the role and the
headline. Perform's `Paused` update SHALL carry the cue it paused on, of either kind.

#### Scenario: Status's questions
- **WHEN** a flow asks at step 1 and a surface sends a status request
- **THEN** the result's `questions` holds it, and it validates against the status result schema

#### Scenario: Perform pausing on a question
- **WHEN** a flow's step 1 asks
- **THEN** perform sends a `Paused` update whose cue is of kind `answer`, with the role and the headline
