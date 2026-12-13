# questions Specification

## Purpose

Capability: `cap:cues`, `cap:escalation`, `cap:cli`

Defines questions: the question's shape and its published schema, `ask` as a flow's tool step, who a question goes
to, how `troupe question` shows it and `troupe answer` answers it and carries the performance on, and how status,
logs and lineage record and show a question and its answer.

## Requirements

### Requirement: A question's shape is a published schema
`protocol/schemas/question.schema.json` SHALL define a question, both as it's asked and as it's recorded: a
`headline`, which is required; a `synopsis`; `detail`; `answer`, a type declaration of one of the eight value types,
which is required; an optional `recommendation`, an answer plus a `rationale`; and `to`, the role it's for. At least
one of `synopsis` and `detail` SHALL be required. The schema SHALL be strict, like every protocol schema.

#### Scenario: A question validates
- **WHEN** a question with a headline, a synopsis and a `yes-no` answer is checked against the schema
- **THEN** it validates

#### Scenario: A headline alone
- **WHEN** a question has a headline and an answer type, but no synopsis or detail
- **THEN** the schema refuses it

### Requirement: A question's headline, synopsis and detail have set forms
A question's `headline` SHALL be one line of 1 to 120 characters, with no control character and no surrounding
whitespace. Its `synopsis` SHALL be text that isn't blank. Its `detail` SHALL be a list of one or more items, each
exactly one of: `text`; a `url` (http or https); a `path` in the worktree, relative, with no `..` part; or a troupe
reference `ref` (`performance` or `diff`).

#### Scenario: A headline too long
- **WHEN** a question's headline is 121 characters
- **THEN** the schema refuses it

#### Scenario: A detail item that is two things
- **WHEN** a detail item has both `text` and `url`
- **THEN** the schema refuses it

### Requirement: The format expresses a gate with nothing gate-specific
A gate's decision SHALL be expressible as a question using only the format's general parts.

#### Scenario: The gate test case
- **WHEN** a question has the headline "Keep writer's changes?", a detail of the changed files, the diff's reference
  and the reason it came here as text, and a `choice` answer with the options "Keep" (consequence "applied to your
  working tree") and "Discard" (consequence "worktree removed")
- **THEN** it validates against the question schema, with no field that names a gate

### Requirement: An ask step is checked when the flow is set or swept
A flow's `ask` step SHALL take its question in `with`: `headline`, `synopsis`, `detail`, `answer`, `recommendation`
and `to`, of which `headline` and `answer` are required. When the flow is set, merged or swept, each `ask` step SHALL
be checked whole. A step that fails the check SHALL be refused, naming the flow, the step, the field and what's valid,
and never repeating the value. Nothing SHALL be recorded.

#### Scenario: A flow with an ask step
- **WHEN** a person sets the flow `review` with steps `{tool: ask, with: {headline: "Ship the writer's change to
  reviewers?", synopsis: "writer changed the CLI's flags; see the diff.", answer: {type: yes-no}}}` and reviewer
- **THEN** config holds the flow with two steps, the first an `ask` step

#### Scenario: A hand edit swept
- **WHEN** a person edits a flow's file to remove an `ask` step's headline, and runs a command that sweeps
- **THEN** the sweep refuses it as setting it would, and config keeps the flow as it was

### Requirement: An ask step's check covers each field and the recommendation
An `ask` step SHALL fail its check for a field the question doesn't take, a malformed field, neither a synopsis nor
detail, or a recommendation that isn't a valid answer of the question's type.

#### Scenario: A headline alone in a flow
- **WHEN** a person sets a flow whose `ask` step has a headline and an answer type, and no synopsis or detail
- **THEN** it is refused, naming the step and that a question needs a synopsis or detail as well as its headline

#### Scenario: A recommendation that isn't an option
- **WHEN** a person sets a flow whose `ask` step's answer is a choice of "Keep" and "Discard", and its recommendation
  is "Maybe"
- **THEN** it is refused, naming `with.recommendation.answer` and the options Keep and Discard, without "Maybe"

#### Scenario: A recommendation outside a number's bounds
- **WHEN** a person sets a flow whose `ask` step's answer is a number with `max: 10`, and its recommendation is 12
- **THEN** it is refused, naming `with.recommendation.answer` and the range, without 12

### Requirement: An ask step's question holds no references, and its answer is never referenced
An `ask` step's `with` SHALL be read as its question only, never as step-references' references. A later tool step's
reference to an `ask` step's `answer` output SHALL be refused when the flow is set, merged or swept: the answer is JSON
of a shape, not a typed value, and a reference takes a typed value. Its text outputs, such as `reason`, MAY be named.

#### Scenario: An ask step beside a flow's inputs
- **WHEN** a person sets a flow with an input `delay`, an `ask` step whose answer is `{type: yes-no}`, and a `wait`
  whose `for` is `{input: delay}`
- **THEN** config holds the flow, and doesn't read the ask's `answer` as a reference

#### Scenario: A reference to an ask's answer
- **WHEN** a person sets a flow whose `wait` step's `for` is `{step: ship, output: answer}`, naming an `ask` step
- **THEN** it is refused, naming the step, `with.for` and that the answer is JSON of a shape, not a typed value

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

### Requirement: Perform stops at a question and says how to answer it
Once an `ask` step's run has paused, `perform` SHALL stop without running the next step, and exit 4 (`WAITING`). It
SHALL write `troupe: step <k>/<n> ask: waiting for an answer from <role>` to standard error, and on standard output
the headline and the commands that read and answer the question.

#### Scenario: Performing a flow that asks
- **WHEN** a person runs `troupe perform review`, whose step 1 asks "Ship the writer's change to reviewers?"
- **THEN** step 1's run records a pause whose cue holds that question for `director`, reviewer doesn't start, perform
  names `troupe question <performance>` and `troupe answer <performance>`, and it exits 4

### Requirement: A question goes to a role through config's layers
A question's role SHALL be resolved when it's asked, from the `ask` step's `with.to`, else the theatre's
`questions.to`, else the built-in default `director`, using config as it was at the performance's start. The recorded
question SHALL carry the role and its source: `step`, `theatre` or `default`. In 0.6.0 the only valid role SHALL be
`director`. A `to` that's present but names any other role SHALL be refused when it's set, naming `director`, and
nothing SHALL be recorded.

#### Scenario: No role anywhere
- **WHEN** an `ask` step has no `to` and the theatre sets no `questions.to`
- **THEN** its question is recorded for `director`, with source `default`

#### Scenario: The theatre's role
- **WHEN** the theatre sets `questions.to` to `director`, and an `ask` step has no `to`
- **THEN** its question is recorded for `director`, with source `theatre`

#### Scenario: The step's role
- **WHEN** an `ask` step has `to: director`
- **THEN** its question is recorded for `director`, with source `step`

#### Scenario: A role that can't be asked
- **WHEN** a person sets a flow whose `ask` step has `to: reviewer`
- **THEN** it is refused, naming the step's `with.to` and that `director` is the only role that can be asked, and
  nothing is recorded

#### Scenario: The theatre's role edited while a question waits
- **WHEN** a flow started with no theatre `questions.to`, and a person sets one before its `ask` step starts on
  resume
- **THEN** the question is recorded with source `default`, as config was at the performance's start

### Requirement: Troupe question shows the whole brief
`troupe question <id>`, given the performance or any of its runs by id or prefix, SHALL show the open question: its
headline, synopsis and detail, with links shown as links (a URL as itself, a path, a troupe reference as the command
that shows it); its answer type, with a choice's options or a yes-no's consequences, or a number's bounds and unit;
its recommendation and rationale; the role it's for, who asked and when; and the command that answers it.

#### Scenario: Reading a question
- **WHEN** a person runs `troupe question 01JD6` while performance 01JD6… asks "Ship the writer's change to
  reviewers?" with a yes-no answer
- **THEN** it shows the headline, the synopsis, that the answer is yes or no, that it's for director, that flow
  review's step 1 asked it and when, and `troupe answer 01JD6 <value> --reason TEXT`

#### Scenario: A choice's options
- **WHEN** the open question's answer is a choice of "Keep" (applied to your working tree) and "Discard" (worktree
  removed), with a recommendation of Keep because "the tests pass"
- **THEN** `troupe question` shows both options with their consequences, and the recommendation Keep with "the tests
  pass"

### Requirement: Troupe question reads only an open question
With `--json`, `troupe question` SHALL print the same as data. A performance with no open question SHALL be refused
with `performance.not-asking`, whose fix names only commands its state allows.

#### Scenario: As JSON
- **WHEN** a person runs `troupe question 01JD6 --json`
- **THEN** it prints the recorded question, the performance, the run, the step and when it was asked

#### Scenario: Nothing open
- **WHEN** a person runs `troupe question <performance>` for a performance paused on a wait
- **THEN** it is refused with `performance.not-asking`, and its fix names `troupe resume <performance>`

### Requirement: Troupe answer records an answer checked against its type
`troupe answer <id> <value> --reason TEXT` SHALL parse the value by the question's answer type: a choice by an
option's label; a number, a duration, a date, a time or a datetime in the value types' forms; `yes` or `no`; or text
as given. It SHALL record the answer with the person who gave it, their reason and the role. A value the type refuses
SHALL be refused with `question.invalid-answer`, naming what's valid, and nothing SHALL be recorded.

#### Scenario: A yes-no answered
- **WHEN** a person runs `troupe answer 01JD6 yes --reason "looks fine"` while 01JD6… asks a yes-no question
- **THEN** the answer `yes` is recorded, with that person, their reason and role `director`

#### Scenario: Not yes or no
- **WHEN** a person runs `troupe answer 01JD6 y --reason "ok"` on a yes-no question
- **THEN** it is refused with `question.invalid-answer`, naming `yes` and `no`, and nothing is recorded

#### Scenario: Not an option
- **WHEN** a person runs `troupe answer 01JD6 maybe --reason "unsure"` on a choice of keep and drop
- **THEN** it is refused with `question.invalid-answer`, naming the options keep and drop

#### Scenario: Outside a number's range
- **WHEN** a person answers `12` to a number question with `max: 10`
- **THEN** it is refused with `question.invalid-answer`, naming the range

### Requirement: An answer is given in exactly one form, with a reason
`--choice LABEL`, repeatable, SHALL give several labels for a choice with `several: true`, and `--other TEXT` free
text for a choice with `other: allowed`. `--recommended` SHALL take the recorded recommendation, and SHALL be refused
with `question.no-recommendation` when there is none. Exactly one of a value, `--choice`, `--other` and
`--recommended` SHALL be given, with `--reason`; anything else is a usage error, and nothing SHALL be recorded.

#### Scenario: Several choices
- **WHEN** a person runs `troupe answer 01JD6 --choice Linux --choice macOS --reason "both CIs"` on a choice with
  `several: true`
- **THEN** the answer records Linux and macOS, in the options' order

#### Scenario: Something else
- **WHEN** a person runs `troupe answer 01JD6 --other "wait for the release" --reason "freeze"` on a choice with
  `other: allowed`
- **THEN** the answer records that free text in place of an option

#### Scenario: Something else not allowed
- **WHEN** a person gives `--other` on a choice without `other: allowed`
- **THEN** it is refused with `question.invalid-answer`, naming the options

#### Scenario: Taking the recommendation
- **WHEN** a person runs `troupe answer 01JD6 --recommended --reason "agreed"` on a question recommending Keep
- **THEN** the answer Keep is recorded, marked as the recommendation

#### Scenario: No reason
- **WHEN** a person runs `troupe answer 01JD6 yes`
- **THEN** it is refused as a usage error naming `--reason`, and nothing is recorded

### Requirement: An answer is read in the answering machine's zone
The answer SHALL be checked with the answering machine's clock and zone: a datetime without an offset, or a time
without a declared zone, takes that zone. When the machine's zone can't be named, the answer SHALL be refused with
`environment.zone-unknown`, its fix naming `TZ`, and nothing SHALL be recorded: troupe never reads it in UTC instead.

#### Scenario: No zone to read the answer in
- **WHEN** a person runs `troupe answer 01JD6 yes --reason "ok"` on a machine whose `TZ` isn't an IANA zone name
- **THEN** it is refused with `environment.zone-unknown`, naming `TZ`, and nothing is recorded

#### Scenario: A datetime without an offset
- **WHEN** a person in Sydney answers `2026-12-24T09:00` to a datetime question
- **THEN** the answer is recorded as `2026-12-24T09:00:00+11:00`

### Requirement: Answering carries the performance on
Once an answer is accepted, `troupe answer` SHALL record it with the ask run's end, whose output is the answer, its
reason, who answered and in which role, then run the remaining steps in the foreground, with config as it was at the
performance's start. It SHALL send perform's updates, print as `perform` does and exit as `perform` does (0, 1, 4 or
130). When the ask was the last step, the performance SHALL end, landing any work that waits to be kept at the end.

#### Scenario: The issue's flow
- **WHEN** `troupe perform review` asked and exited 4, and a person runs `troupe answer 01JD6 yes --reason "looks
  fine"`
- **THEN** step 1's run records the answer and its end, reviewer runs and is told the answer, and answer exits as
  perform would

#### Scenario: The next step's brief
- **WHEN** step 1 asked "Ship the writer's change to reviewers?" and ada answered yes with "looks fine"
- **THEN** reviewer's direction says the step before asked director that question and ada answered yes, as director,
  with "looks fine"

#### Scenario: Reading the answer's output
- **WHEN** step 2 reads `.troupe/performance/1-ask/output.json`
- **THEN** it reads the answer as a typed value, the reason, who answered and the role, and
  `.troupe/performance/1-ask/question.json` holds the recorded question

#### Scenario: Answering the last step
- **WHEN** a flow of writer then ask has writer's work approved to keep at the end, and the question is answered
- **THEN** writer's work lands, the performance ends `completed`, and answer exits 0

### Requirement: A question is answered once, in its home, by its role's holder
Answering SHALL be decided from the performance's recorded events, and decided again while holding its claim. It SHALL
be refused with `performance.not-asking` when the performance has no open question, including one already answered;
and outside the performance's home, or while something drives it, as approve is.

#### Scenario: Answered twice
- **WHEN** a question was answered, and a person runs `troupe answer <performance> no --reason "changed my mind"`
- **THEN** it is refused with `performance.not-asking`, and nothing is recorded

#### Scenario: Two answers at once
- **WHEN** two people answer the same question at the same moment on the same clone
- **THEN** one answer is recorded, and the other is refused with `performance.not-asking`

#### Scenario: Another clone
- **WHEN** a flow asks in clone A, and a person in clone B, which pulled its events, runs `troupe answer`
- **THEN** it is refused as approve is outside the performance's home

### Requirement: Only a person holds director until roles config
Until roles config exists, `director` SHALL be held by any person whose identity resolves in the theatre. An answer
from an identity whose kind is `agent` SHALL be refused with `question.not-a-holder`, naming the role and that only a
person holds it until roles config.

#### Scenario: An agent answering
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe answer <performance> yes --reason "fine"` is run
- **THEN** it is refused with `question.not-a-holder`, and the question stays open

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

### Requirement: A performance that asks can be diffed and discarded
While a performance asks, `troupe diff <performance>` SHALL show the work so far, and `troupe discard <performance>`
SHALL discard it as it discards a paused performance, ending the ask run `cancelled` with no answer.

#### Scenario: Discarding a question
- **WHEN** writer changed `src/a.txt`, step 2 asks, and a person runs `troupe discard <performance>`
- **THEN** writer's changes are discarded, the ask run ends `cancelled` with no answer, and the performance ends
  `rejected`

### Requirement: Answering can be rehearsed
`troupe answer <id> <value> --reason TEXT --rehearse` SHALL make every check answering makes, the value's parse
included, show the remaining steps as perform's rehearsal does, and record nothing.

#### Scenario: Rehearsing a wrong answer
- **WHEN** a person runs `troupe answer 01JD6 maybe --reason "x" --rehearse` on a yes-no question
- **THEN** it is refused with `question.invalid-answer`, and nothing is recorded

#### Scenario: Rehearsing a right answer
- **WHEN** a person runs `troupe answer 01JD6 yes --reason "fine" --rehearse`
- **THEN** it shows the remaining steps' rehearsal, the question stays open, and nothing is recorded

### Requirement: Ctrl-C before an answer is recorded leaves the question open
A Ctrl-C after `troupe answer` has started but before its answer is recorded SHALL record nothing: the question SHALL
stay open, and `troupe answer` SHALL exit 130.

#### Scenario: Interrupted before recording
- **WHEN** a person presses Ctrl-C while `troupe answer` waits for the performance's claim
- **THEN** nothing is recorded, the question is still open, and answer exits 130

### Requirement: Status lists open questions first
`troupe status` without a run SHALL list every open question that can be answered here, whatever the limit on runs
listed, before the open cues and the runs, each as `<performance> <performed> step <k>/<n> asks <role>: "<headline>"`,
newest first. A question whose performance's home is elsewhere SHALL NOT be listed.

#### Scenario: The issue's status
- **WHEN** performance 01JD6… of the flow review asks "Ship the writer's change to reviewers?" at step 1 of 2, and a
  person runs `troupe status`
- **THEN** it lists `01JD6  review  step 1/2 asks director: "Ship the writer's change to reviewers?"` first, before
  any open cue or run

#### Scenario: Status as JSON
- **WHEN** a person runs `troupe status --json` while a flow asks at step 1
- **THEN** its `questions` list holds the performance, the run, the step, the role, the headline and when it was
  asked, and the performance's state is `waiting` with an `answer` cue

#### Scenario: Nothing asked
- **WHEN** no performance asks a question
- **THEN** `troupe status` lists no questions

#### Scenario: A question whose home is elsewhere
- **WHEN** a flow asks in clone A, and a person in clone B, which pulled its events, runs `troupe status`
- **THEN** no question is listed for it

### Requirement: A performance waiting on a question says so
A performance waiting on a question SHALL be in state `waiting`, its status line saying `step <k>/<n> ask: waiting for
an answer from <role>`, and its summary's cue SHALL name the step, the tool `ask`, the kind `answer`, the role and the
headline.

#### Scenario: A waiting performance's line
- **WHEN** performance 01JD6… of the flow review asks director at step 1 of 2, and a person runs `troupe
  status`
- **THEN** its line ends `review  step 1/2 ask: waiting for an answer from director`

### Requirement: Logs show the question and its answer
An ask run's log SHALL show the question asked (its headline and role) and, once answered, the answer with who gave
it, in which role and their reason, in the order they were recorded. `troupe status <run>` SHALL show the same for an
ask run.

#### Scenario: Logs of an answered question
- **WHEN** a person runs `troupe logs` on an ask run that ada answered yes with "looks fine"
- **THEN** it shows the question for director, then ada's answer yes, as director, with "looks fine", then the end

### Requirement: The question and its answer are events with lineage
The question SHALL be recorded in its run's pause, with troupe's lineage. The answer SHALL be its own event on the ask
run, recorded with the run's end in one batch, whose lineage names who answered, via the surface they used, with their
reason, and whose payload holds the answer as a typed value, the role they answered in, and whether it was the
recommendation.

#### Scenario: The answer's lineage
- **WHEN** ada answers yes with `--reason "looks fine"`
- **THEN** the answer event's lineage names ada, via cli, with reason "looks fine", and its payload holds `yes`, role
  `director` and that it wasn't the recommendation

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

### Requirement: An agent can ask a question mid-step
An agent whose actor (or flow step) lists `ask` in `tools`, on a runner that can resume, SHALL be offered `ask`
mid-step. A valid call SHALL pause its run on the question, as a flow's `ask` step pauses on its own, and the agent
SHALL carry on in the same run once the question is answered, with the answer as the call's result.

#### Scenario: The issue's example
- **WHEN** writer's actor lists `tools: [ask]`, and writer calls `ask` with the headline "Keep the v1 flag or drop
  it?", a synopsis, a choice of `keep` and `drop`, and the recommendation `drop` with "unused since 0.3"
- **THEN** writer's run records a pause whose cue holds that question for `director`, by writer, and `perform` exits 4

### Requirement: An agent's question brings a recommendation
An agent's `ask` call SHALL include a recommendation, an answer and its rationale. The answer SHALL be a valid answer
of the question's type, within its bounds, read with the clock and zone of the machine that runs the step.

#### Scenario: No recommendation
- **WHEN** an agent calls `ask` with a headline, a synopsis and a choice answer, and no recommendation
- **THEN** the call's result is an error saying an agent's question needs a recommendation, and nothing is paused

#### Scenario: A recommendation outside the bounds
- **WHEN** an agent's question's answer is a number with `max: 10`, and its recommendation is 12
- **THEN** the call's result is an error naming `recommendation.answer` and the range, and nothing is paused

### Requirement: A malformed question from an agent is an error result
A malformed `ask` call SHALL be an error result in the same turn, naming each field that's wrong and what's valid, as
config names it for a flow's `ask` step, without `with.`. The run SHALL go on, unpaused, and the agent MAY ask again.

#### Scenario: A headline alone
- **WHEN** an agent calls `ask` with a headline, an answer type and a recommendation, and no synopsis or detail
- **THEN** the call's result is an error saying a question needs a synopsis or detail as well as its headline, and
  the agent goes on

#### Scenario: An answer type that doesn't parse
- **WHEN** an agent calls `ask` whose answer is `{type: colour}`
- **THEN** the call's result is an error naming `answer` and the types an answer can be, and the agent goes on

#### Scenario: Asking again
- **WHEN** an agent's first `ask` call was an error, and its next call is valid
- **THEN** the run pauses on the second call

### Requirement: An agent's question can only be for director
An agent's `ask` call whose `to` names any role other than `director` SHALL be an error result naming `director` as
the only role that can be asked.

#### Scenario: Asking a reviewer
- **WHEN** an agent calls `ask` with `to: reviewer`
- **THEN** the call's result is an error naming `to` and `director`, and nothing is paused

### Requirement: An agent's question goes to a role through the call and config's layers
An agent's question's role SHALL be its call's `to`, else its actor's `questions.to`, else the theatre's
`questions.to`, else `director`, read from config as it was at the performance's start. The recorded question SHALL
carry the source: `call`, `actor`, `theatre` or `default`.

#### Scenario: Nothing set anywhere
- **WHEN** an agent's call has no `to`, and neither its actor nor the theatre sets `questions.to`
- **THEN** the question is recorded for `director`, with source `default`

#### Scenario: The actor's role
- **WHEN** an agent's call has no `to`, and its actor sets `questions.to` to `director`
- **THEN** the question is recorded for `director`, with source `actor`

#### Scenario: The call's role
- **WHEN** an agent's call has `to: director`
- **THEN** the question is recorded for `director`, with source `call`

### Requirement: An agent's call can't set a question's time limit
An agent's `ask` call that holds `timeout` or `onTimeout` SHALL be an error result saying a time limit comes from
config, the actor's or the theatre's `questions.timeout` and `questions.onTimeout`, and nothing SHALL be paused.

#### Scenario: A timeout in the call
- **WHEN** an agent calls `ask` with `timeout: 1h`
- **THEN** the call's result is an error saying `ask` doesn't take `timeout` and that a limit comes from config

### Requirement: An agent's question's limit resolves through the actor and the theatre
An agent's question's `timeout` SHALL be its actor's `questions.timeout`, else the theatre's, else no limit; an
actor's `never` SHALL be no limit. Its `onTimeout` SHALL be the actor's, else the theatre's, else `fail`. Each
recorded source SHALL be `actor`, `theatre` or `default`, read from config at the performance's start.

#### Scenario: The actor's limit
- **WHEN** writer's actor sets `questions.timeout` to `2d`, the theatre sets `questions.onTimeout` to
  `recommendation`, and writer asks at 09:00 on 5 December in Sydney
- **THEN** the question's limit is `2d` from the actor, a deadline of `2026-12-07T09:00:00+11:00`, and takes the
  recommendation, from the theatre

#### Scenario: An actor that opts out
- **WHEN** the theatre sets `questions.timeout` to `1h`, and writer's actor sets `questions.timeout` to `never`
- **THEN** writer's question has no limit

### Requirement: Answering an agent's question carries the agent on
`troupe answer` on a question an agent asked SHALL record the answer on the agent's run, then start its runner again
for the same run with its conversation and the answer (its value, the reason, who answered and the role) as the
call's result. It SHALL then go on as `perform` would, and exit as `perform` does.

#### Scenario: ada answers two days later
- **WHEN** writer asked "Keep the v1 flag or drop it?" and `perform` exited 4, and two days later ada runs `troupe
  answer <performance> drop --reason "nobody uses it"`
- **THEN** writer's run records ada's answer `drop`, as director, with "nobody uses it", writer's runner carries on
  with that answer as the call's result, and writer's run ends with its own outcome

#### Scenario: Taking the recommendation
- **WHEN** ada runs `troupe answer <performance> --recommended --reason "agreed"` on writer's question
- **THEN** the answer `drop` is recorded, marked as the recommendation, and writer carries on with it

### Requirement: After the deadline, an agent's question takes its recommendation
After the deadline of an agent's question whose limit takes the recommendation, `troupe resume` SHALL record troupe's
answer, the recommendation, with the reason `no answer by <deadline>; took the recommendation`, and carry the agent
on with it as the call's result. A recommendation that no longer fits SHALL fail the step as a limit that fails does.

#### Scenario: Nobody answered
- **WHEN** writer's question recommending `drop` with `onTimeout: recommendation` passed its deadline unanswered, and
  ada runs `troupe resume <performance>`
- **THEN** troupe's answer `drop` is recorded with that reason, and writer carries on with it

### Requirement: After the deadline, an agent's question can fail its step
After the deadline of an agent's question whose limit fails, `troupe resume` SHALL record the `question.timed-out`
notice, end the agent's run `failed` with its worktree's changes captured, as perform captures a run's at its end, end
the performance `failed`, leave the work so far for `troupe accept` or `troupe discard`, and exit 1.

#### Scenario: Failing writer's step
- **WHEN** writer's question with `onTimeout: fail` passed its deadline unanswered, and a person runs `troupe resume
  <performance>`
- **THEN** writer's run records the notice `question.timed-out` and ends `failed` with its changes, the performance ends
  `failed`, and resume exits 1

#### Scenario: Keeping or throwing away the work it left
- **WHEN** writer wrote `src/a.txt` before asking, and its question's limit failed the step
- **THEN** `troupe accept <performance>` applies writer's change to `src/a.txt`, and `troupe discard <performance>`
  instead leaves `src/a.txt` as it was; either removes writer's worktree

### Requirement: An agent's question is shown as a flow's is, naming the agent
`perform`, `troupe status`, `troupe question` and `troupe logs` SHALL show an agent's open question as they show a
flow's, and SHALL name the actor that asked it.

#### Scenario: Perform's line
- **WHEN** writer asks at step 1 of 2 and its run pauses
- **THEN** perform writes `troupe: step 1/2 writer called ask: waiting for an answer from director` to standard
  error, and the headline, `troupe question <performance>` and `troupe answer <performance>` to standard output

#### Scenario: Reading it
- **WHEN** a person runs `troupe question <performance>` while writer asks
- **THEN** it shows the brief, the recommendation `drop` with "unused since 0.3", that writer asked it at step 1, and
  the command that answers it

#### Scenario: The log
- **WHEN** a person runs `troupe logs` on writer's run after ada answered
- **THEN** it shows writer's `ask` call, the question for director, ada's answer `drop` with "nobody uses it", then
  the carried-on part's events and the end, in that order

### Requirement: A rehearsed ask shows its role and time limit
A rehearsal of a flow SHALL show each ask step's role as it would resolve when the step starts (the step's `to`, else
the theatre's `questions.to`, else `director`), with where it came from, and its time limit through the layers: the
timeout and `onTimeout`, each with where it came from, or no limit. It SHALL show no deadline, since the question
isn't asked, and SHALL record and open no question.

#### Scenario: An ask with the theatre's role and a step's timeout
- **WHEN** the theatre's `questions.to` is `director`, and a person rehearses a flow whose ask step sets `timeout: 2h`
  and no `to`
- **THEN** the rehearsal shows the ask going to `director` from the theatre, with a 2h timeout from the step and
  onTimeout `fail` by default, and `troupe status` lists no open question

#### Scenario: An ask with no limit
- **WHEN** no layer sets a timeout for an ask step, and a person rehearses its flow
- **THEN** the rehearsal shows the ask going to `director` by default, with no time limit
