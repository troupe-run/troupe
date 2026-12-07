## ADDED Requirements

### Requirement: A question's time limit is set only in config
A flow's `ask` step SHALL take `timeout` and `onTimeout` beside `tool`, never in `with`. `timeout` is a duration in
the value types' form, longer than zero, or `never`. `onTimeout` is `recommendation` or `fail`. The theatre SHALL take
`questions.timeout` (a duration) and `questions.onTimeout`. A value that's present but malformed SHALL be refused when
it's set, naming the setting and what's valid, never repeating the value.

#### Scenario: An ask step with a limit
- **WHEN** a person sets a flow whose `ask` step has `timeout: 2d` and `onTimeout: recommendation`, and a
  recommendation
- **THEN** config holds the flow with that step's `timeout` and `onTimeout`

#### Scenario: A limit inside the question
- **WHEN** a person sets a flow whose `ask` step's `with` holds `timeout: 2d`
- **THEN** it is refused, naming `with.timeout` as a field the question doesn't take, and that a limit is set on the
  step itself

#### Scenario: A timeout that isn't a duration
- **WHEN** a person sets a flow whose `ask` step has `timeout: soon`
- **THEN** it is refused, naming the step's `timeout`, the duration form and `never`, without "soon"

#### Scenario: A timeout of zero
- **WHEN** a person runs `troupe config set theatre.questions.timeout=0s`
- **THEN** it is refused, naming `theatre.questions.timeout` and that a limit is longer than zero

#### Scenario: never at the theatre
- **WHEN** a person runs `troupe config set theatre.questions.timeout=never`
- **THEN** it is refused, naming `theatre.questions.timeout` and that it takes a duration: unset it for no limit

### Requirement: Each limit setting resolves through the layers on its own
An `ask` step's `timeout` SHALL be the step's, else the theatre's `questions.timeout`, else no limit. A step's
`timeout: never` SHALL be no limit, whatever the theatre sets. Its `onTimeout` SHALL be the step's, else the theatre's
`questions.onTimeout`, else `fail`. Both SHALL be read from config as it was at the performance's start.

#### Scenario: No limit anywhere
- **WHEN** neither an `ask` step nor the theatre sets `timeout`
- **THEN** its question has no limit, and waits until it's answered or discarded

#### Scenario: The theatre's limit and the step's choice
- **WHEN** the theatre sets `questions.timeout` to `1h`, and an `ask` step with a recommendation sets
  `onTimeout: recommendation`
- **THEN** its question's limit is `1h` from the theatre, and takes the recommendation, from the step

#### Scenario: A limit with no onTimeout
- **WHEN** an `ask` step sets `timeout: 2d`, and nothing sets `onTimeout`
- **THEN** its question's limit is `2d` from the step, and fails the step, the built-in default

#### Scenario: A step that opts out
- **WHEN** the theatre sets `questions.timeout` to `1h`, and an `ask` step sets `timeout: never`
- **THEN** its question has no limit

#### Scenario: The theatre's limit edited while a flow runs
- **WHEN** a flow started with no theatre `questions.timeout`, and a person sets one before its `ask` step starts on
  resume
- **THEN** the question has no limit, as config was at the performance's start

### Requirement: A limit that takes a recommendation needs one
Config SHALL refuse an `ask` step with no recommendation whose resolved limit is a timeout with `onTimeout:
recommendation`. This SHALL hold when the flow is set, merged or swept, and when the theatre's `questions.timeout` or
`questions.onTimeout` is set, merged or swept. Unsetting either never makes such a limit. The refusal SHALL name the flow, the step and the settings that make
the limit, and nothing SHALL be recorded.

#### Scenario: The step's own settings
- **WHEN** a person sets a flow whose `ask` step has no recommendation, `timeout: 1h` and `onTimeout:
  recommendation`
- **THEN** it is refused, naming the step's `onTimeout` and that the question has no recommendation to take

#### Scenario: The theatre's setting leaves such a step
- **WHEN** a flow's `ask` step has `timeout: 1h` and no recommendation, and a person runs `troupe config set
  theatre.questions.onTimeout=recommendation`
- **THEN** it is refused, naming the flow, the step and `theatre.questions.onTimeout`, and config is unchanged

#### Scenario: A flow set under the theatre's settings
- **WHEN** the theatre sets `questions.timeout` to `1h` and `questions.onTimeout` to `recommendation`, and a person
  sets a flow whose `ask` step has no recommendation
- **THEN** it is refused, naming the step and both theatre settings

#### Scenario: No limit, no need
- **WHEN** the theatre sets `questions.onTimeout` to `recommendation` and no `timeout`, and a person sets a flow whose
  `ask` step has no recommendation and no `timeout`
- **THEN** config holds the flow

### Requirement: A question records its limit when it's asked
When an `ask` step with a limit starts, its recorded question SHALL hold the limit: the timeout, the deadline (when it
was asked plus the timeout, as an absolute instant with the asking machine's offset), `onTimeout`, and where each
setting came from (`step`, `theatre` or `default`). A question with no limit SHALL hold none.

#### Scenario: A limit recorded
- **WHEN** an `ask` step with `timeout: 2d` from the step and no `onTimeout` starts at 09:00 on 5 December in Sydney
- **THEN** its recorded question's limit is `2d` from the step, a deadline of `2026-12-07T09:00:00+11:00`, and `fail`
  from the default

### Requirement: Resume before a question's deadline is refused
`troupe resume` on a performance that asks a question with no limit, or before its deadline, SHALL be refused with
`performance.asking`, naming the deadline when there is one, `troupe question <performance>` and `troupe answer
<performance>`. `--now` SHALL NOT cut a question short: it is refused the same way. Nothing SHALL be recorded.

#### Scenario: Before the deadline
- **WHEN** a question's deadline is 09:00 tomorrow, and a person runs `troupe resume <performance>`
- **THEN** it is refused with `performance.asking`, naming the deadline, `troupe question` and `troupe answer`

#### Scenario: --now on a question
- **WHEN** a person runs `troupe resume <performance> --now --reason "in a hurry"` before a question's deadline
- **THEN** it is refused with `performance.asking`, naming `troupe answer`, and nothing is recorded

### Requirement: After the deadline, resume can take the recommendation
After the deadline of a question whose limit takes the recommendation, `troupe resume` SHALL record the
recommendation as the answer, marked as the recommendation, with troupe's lineage (a `system` actor) and the reason
`no answer by <deadline>; took the recommendation`. It SHALL then carry the performance on as an answer does. The
run's end SHALL be recorded as the person who resumed.

#### Scenario: Taking the recommendation
- **WHEN** a question recommending Keep with `onTimeout: recommendation` passed its deadline, 2026-12-07 09:00+11:00,
  unanswered, and ada runs `troupe resume <performance>`
- **THEN** the answer Keep is recorded, marked as the recommendation, by troupe with the reason "no answer by
  2026-12-07 09:00+11:00; took the recommendation", the ask run's end is ada's, and the next step runs

#### Scenario: The next step is told troupe answered
- **WHEN** troupe took the recommendation Keep after the deadline
- **THEN** the next step's direction says troupe answered Keep, as director, with that reason

### Requirement: After the deadline, resume can fail the step
After the deadline of a question whose limit fails, `troupe resume` SHALL record a notice `question.timed-out`, naming
the deadline, with troupe's lineage, then the ask run's end `failed` and the performance's end `failed`. The work
before it SHALL wait for `troupe accept` or `troupe discard`, as after any failed step, and resume SHALL exit 1.

#### Scenario: Failing the step
- **WHEN** writer changed `src/a.txt`, step 2 asks with `onTimeout: fail`, its deadline has passed unanswered, and a
  person runs `troupe resume <performance>`
- **THEN** the ask run records the notice `question.timed-out` and ends `failed`, the performance ends `failed`,
  writer's changes are unsettled, and resume exits 1

### Requirement: A recommendation that no longer fits after the deadline fails the step
After the deadline of a question whose limit takes the recommendation, `troupe resume` SHALL first check the
recommendation against the answer type with the resuming machine's clock and zone, as `troupe answer --recommended`
does. One that no longer fits, such as a date a `today` bound has passed, SHALL NOT be recorded: resume SHALL fail the
step as a limit that fails does, its `question.timed-out` notice saying the recommendation no longer fits. Only this
check asks for the zone.

#### Scenario: A date recommendation that has passed
- **WHEN** a question whose answer is a date from today, recommending 2026-12-06, with `onTimeout: recommendation`,
  passed its deadline, and ada runs `troupe resume <performance>` on 2026-12-08
- **THEN** no answer is recorded, a `question.timed-out` notice says the recommendation no longer fits, the step and
  the performance fail, and the work waits for `troupe accept` or `troupe discard`

### Requirement: An answer given after the deadline still wins
`troupe answer` SHALL be decided as it is without a limit, before and after the deadline, until the question is
answered or resumed.

#### Scenario: A late answer
- **WHEN** a question with `onTimeout: fail` passed its deadline, and a person runs `troupe answer <performance> yes
  --reason "sorry, late"` before anyone resumes
- **THEN** the answer is recorded as theirs, and the performance carries on

#### Scenario: Answering after troupe answered
- **WHEN** troupe took a question's recommendation after its deadline, and a person runs `troupe answer`
- **THEN** it is refused with `performance.not-asking`

### Requirement: Troupe question shows the limit
`troupe question` SHALL show a question's deadline and what resume does after it: takes the recommendation, or fails
the step. Once the deadline has passed it SHALL say the question is overdue. With `--json`, the recorded question
SHALL carry its limit.

#### Scenario: A question with a limit
- **WHEN** a person runs `troupe question 01JD6` before a deadline of 09:00 today, with `onTimeout: recommendation`
- **THEN** it shows the deadline 09:00 and that resume takes the recommendation after it

#### Scenario: An overdue question
- **WHEN** a person runs `troupe question 01JD6` after a deadline of 09:00 today, with `onTimeout: fail`
- **THEN** it shows the question is overdue since 09:00, and that resume fails the step

### Requirement: Status shows an open question's limit
`troupe status` SHALL end an open question's line with its limit: `(until <time>, then <action>)` before the deadline,
and `(overdue since <time>: resume <action>)` after it. Here `<action>` is `takes the recommendation` or `fails the
step`, and `<time>` is shown as a wait's is. A question with no limit SHALL be listed as before. Status's JSON SHALL
carry the deadline, `onTimeout` and whether it's overdue.

#### Scenario: An overdue question listed
- **WHEN** a person runs `troupe status` at 10:00 while 01JD6… asks with a deadline of 09:00 today and `onTimeout:
  recommendation`
- **THEN** its line ends `(overdue since 09:00: resume takes the recommendation)`

#### Scenario: A question before its deadline
- **WHEN** a person runs `troupe status` at 08:00 for the same question
- **THEN** its line ends `(until 09:00, then takes the recommendation)`

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` for an overdue question
- **THEN** its entry in `questions` carries the deadline, `onTimeout` and `overdue: true`

### Requirement: Logs show a question that timed out
An ask run's log SHALL show troupe's answer with its reason when it took the recommendation, or the
`question.timed-out` notice when it failed, then who resumed it and the end.

#### Scenario: Logs of a recommendation taken
- **WHEN** a person runs `troupe logs` on an ask run whose recommendation troupe took after the deadline
- **THEN** it shows the question for director, then troupe's answer with "no answer by …; took the recommendation",
  then the end

### Requirement: Resume after a deadline can be rehearsed
`troupe resume <performance> --rehearse` after a question's deadline SHALL make every check resume makes and record
nothing. With `recommendation`, it SHALL show the remaining steps as perform's rehearsal does. With `fail`, it SHALL say
the step would fail.

#### Scenario: Rehearsing a failure
- **WHEN** a person rehearses resuming a performance whose question with `onTimeout: fail` is overdue
- **THEN** it says the step would fail, the question stays open, and nothing is recorded

## MODIFIED Requirements

### Requirement: Asking pauses the performance on its question
When an `ask` step starts, its run SHALL record a pause whose cue is an answer, holding the question as asked: its
headline, synopsis and detail, with each troupe reference resolved to the asking performance; its answer type; its
recommendation as a typed value, when it has one; the role it's for, with that role's source; and its limit, when it
has one. A question SHALL wait until it's answered, its performance is discarded, or it's resumed after its deadline.

#### Scenario: A reference to the diff
- **WHEN** an `ask` step's detail holds `{ref: diff}`, and the step starts in performance 01JD6…
- **THEN** the recorded question's detail holds a reference to the diff of performance 01JD6…

#### Scenario: A recommendation that no longer fits when asked
- **WHEN** an `ask` step's answer is a date with `min: today`, its recommendation is 2026-12-10, and the step starts on
  2026-12-11
- **THEN** its run ends `failed` with a notice naming `recommendation.answer` and the bounds, the performance ends
  `failed`, and perform exits 1

#### Scenario: A question with no limit waits
- **WHEN** a question with no limit was asked two weeks ago and nobody has answered it
- **THEN** the performance still asks it

### Requirement: The flow decider has an asking phase
While a performance's latest run is paused on an answer cue, the performance SHALL be asking. `troupe answer` is
decided as above. `troupe resume` SHALL be decided by the question's limit, as above. Approve, reject and accept SHALL
be refused, their fix naming `troupe answer <performance>` and `troupe discard <performance>`.

#### Scenario: Resuming a question
- **WHEN** a flow asks at step 1 with no limit, and a person runs `troupe resume <performance>`
- **THEN** it is refused with `performance.asking`, naming `troupe question <performance>` and `troupe answer
  <performance>`

#### Scenario: Approving a question
- **WHEN** a flow asks at step 2, and a person runs `troupe approve <performance>`
- **THEN** it is refused, and its fix names `troupe answer <performance>` and `troupe discard <performance>`

### Requirement: An answer comes after its question, at most once
A run SHALL record an answer only after a pause on an answer cue and before its end, and at most once. A run paused on
an answer cue SHALL be ended only after its answer, `cancelled` when its performance is discarded, or `failed` when its
question timed out. Any other order SHALL be refused as out of sequence.

#### Scenario: An answer to a wait
- **WHEN** troupe would record an answer on a run paused on a time cue
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

#### Scenario: Ending a question unanswered
- **WHEN** troupe would record a `succeeded` end of an ask run that wasn't answered
- **THEN** it is refused with `run.out-of-sequence`, and nothing is recorded

#### Scenario: Failing a question that timed out
- **WHEN** troupe records a `failed` end of an ask run that wasn't answered, after its timed-out notice
- **THEN** it is recorded
