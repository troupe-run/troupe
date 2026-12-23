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
question SHALL carry the role and its source: `step`, `theatre` or `default`. A `to` SHALL name a declared role (spec:
roles), held or not; one that doesn't SHALL be refused when the flow is set or swept, naming `with.to` and the declared
roles.

#### Scenario: No role anywhere
- **WHEN** an `ask` step has no `to` and the theatre sets no `questions.to`
- **THEN** its question is recorded for `director`, with source `default`

#### Scenario: The theatre's role
- **WHEN** the theatre sets `questions.to` to `director`, and an `ask` step has no `to`
- **THEN** its question is recorded for `director`, with source `theatre`

#### Scenario: The step's role
- **WHEN** an `ask` step has `to: director`
- **THEN** its question is recorded for `director`, with source `step`

#### Scenario: A declared role nobody holds
- **WHEN** config declares `qa` and nobody holds it, and an `ask` step has `to: qa`
- **THEN** the flow is recorded, and its question is recorded for `qa`, with source `step`

#### Scenario: A role that can't be asked
- **WHEN** config declares only `director` and `qa`, and a person sets a flow whose `ask` step has `to: reviewer`
- **THEN** it is refused, naming the step's `with.to` and the declared roles `director` and `qa`, without "reviewer",
  and nothing is recorded

#### Scenario: A hand-edited flow naming a role that isn't declared
- **WHEN** a person edits `.troupe/flows/review.yaml` so an `ask` step has `to: reviewer`, and runs `troupe sync`
- **THEN** it is refused, naming the file, the step's `with.to` and the declared roles, and nothing is recorded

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

### Requirement: A performance that asks can be diffed and discarded
While a performance asks, `troupe diff <performance>` SHALL show the work so far, and `troupe discard <performance>`
SHALL discard it as it discards a paused performance, ending the ask run `cancelled` with no answer.

#### Scenario: Discarding a question
- **WHEN** writer changed `src/a.txt`, step 2 asks, and a person runs `troupe discard <performance>`
- **THEN** writer's changes are discarded, the ask run ends `cancelled` with no answer, and the performance ends
  `rejected`

### Requirement: Answering can be rehearsed
`troupe answer <id> <value> --reason TEXT --rehearse` SHALL make every check answering makes, the value's parse and
whether the person holds the question's role included, show the remaining steps as perform's rehearsal does, and
record nothing.

#### Scenario: Rehearsing a wrong answer
- **WHEN** a person runs `troupe answer 01JD6 maybe --reason "x" --rehearse` on a yes-no question
- **THEN** it is refused with `question.invalid-answer`, and nothing is recorded

#### Scenario: Rehearsing a right answer
- **WHEN** a person runs `troupe answer 01JD6 yes --reason "fine" --rehearse`
- **THEN** it shows the remaining steps' rehearsal, the question stays open, and nothing is recorded

#### Scenario: Rehearsing an answer for a role you don't hold
- **WHEN** `sam` holds `qa`, and ada runs `troupe answer 01JD6 yes --reason "ok" --rehearse` on a question for `qa`
- **THEN** it is refused with `question.not-held`, and nothing is recorded

### Requirement: Ctrl-C before an answer is recorded leaves the question open
A Ctrl-C after `troupe answer` has started but before its answer is recorded SHALL record nothing: the question SHALL
stay open, and `troupe answer` SHALL exit 130.

#### Scenario: Interrupted before recording
- **WHEN** a person presses Ctrl-C while `troupe answer` waits for the performance's claim
- **THEN** nothing is recorded, the question is still open, and answer exits 130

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

### Requirement: A performance waiting on a question says so
A performance waiting on a question SHALL be in state `waiting`, its status line saying `step <step> (ask): waiting for
an answer from <role>` (no brackets when the step's id is `ask`), and its summary's cue SHALL name the step's id, the tool `ask`, the kind `answer`, the role and the
headline.

#### Scenario: A waiting performance's line
- **WHEN** performance 01JD6… of the flow review asks director at its step `confirm`, and a person runs `troupe
  status`
- **THEN** its line ends `review  step confirm (ask): waiting for an answer from director`

### Requirement: Logs show the question and its answer
An ask run's log SHALL show the question asked (its headline and role) and, once answered, the answer with who gave
it, in which role and their reason, in the order they were recorded. An answer from someone who didn't hold the role
SHALL be shown as an override: for the role, as an override. `troupe status <run>` SHALL show the same for an ask run.

#### Scenario: Logs of an answered question
- **WHEN** a person runs `troupe logs` on an ask run that ada answered yes with "looks fine"
- **THEN** it shows the question for director, then ada's answer yes, as director, with "looks fine", then the end

#### Scenario: Logs of an override
- **WHEN** `sam` holds `qa`, and ada, whose email `ada` lists, answered a question for `qa` yes with `--override`
- **THEN** `troupe logs` shows `answered yes by ada@example.com (person ada), for qa, as an override`, with their reason
- **AND** `troupe status <run>` shows the same

### Requirement: The question and its answer are events with lineage
The question SHALL be recorded in its run's pause, with troupe's lineage. The answer SHALL be its own event on the ask
run, recorded with the run's end in one batch, whose lineage names who answered, via the surface they used, with their
reason, and whose payload holds the answer as a typed value, the role they answered in, whether they held it
(`holder`, never what kind of actor it is), and whether it was the recommendation.

#### Scenario: The answer's lineage
- **WHEN** ada answers yes with `--reason "looks fine"`
- **THEN** the answer event's lineage names ada, via cli, with reason "looks fine", and its payload holds `yes`, role
  `director`, `holder` true and that it wasn't the recommendation

#### Scenario: An override's record
- **WHEN** `sam` holds `qa`, and ada answers a question for `qa` with `--override`
- **THEN** the answer event's payload holds role `qa` and `holder` false, and its lineage actor names the person `ada`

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

### Requirement: A role a question's to names can't be removed
A change that would remove a declared role while a `to` in config still names it (an `ask` step's `with.to`, an
actor's or the theatre's `questions.to`) SHALL be refused, recording nothing, naming each path that names the role and
saying to point it at another role, or unset it, first. Removing a role nobody's `to` names SHALL be recorded as
before.

#### Scenario: Unsetting a role an actor asks
- **WHEN** `actors.writer.questions.to` is `qa`, and a person runs `troupe config unset roles.qa`
- **THEN** it is refused, naming `actors.writer.questions.to`, and `qa` is still declared

#### Scenario: Unsetting a role nothing names
- **WHEN** config declares `qa` and no `to` names it, and a person runs `troupe config unset roles.qa`
- **THEN** it is recorded, and the declared roles are `director` alone

### Requirement: Answering for a role you don't hold needs --override
A person whose identity doesn't hold the question's role (spec: people), an unmatched identity included, SHALL be
refused with `question.not-held` unless they give `--override`, recording nothing. The refusal SHALL name the
performance, the role and its holders, or say nobody holds it, and its fix SHALL name `--override`. With
`--override`, the answer SHALL be recorded. Nothing SHALL be refused because a role has no holder.

#### Scenario: Answering a question you don't hold the role of
- **WHEN** `sam` holds `qa`, a performance 01JD6… asks `qa`, and ada runs `troupe answer 01JD6 yes --reason "ok"`
- **THEN** it is refused with `question.not-held`: "01JD6… is for qa (held by sam); you don't hold qa", its fix
  naming `--override` to answer anyway, and the question stays open

#### Scenario: Answering anyway
- **WHEN** `sam` holds `qa`, and ada runs `troupe answer 01JD6 yes --reason "ok" --override`
- **THEN** the answer is recorded, and the performance carries on

#### Scenario: A role nobody holds
- **WHEN** a question asks `qa`, which nobody holds, and a person answers it without `--override`
- **THEN** it is refused with `question.not-held`, saying nobody holds qa, and its fix names `--override`

#### Scenario: A holder answering
- **WHEN** `sam` holds `qa`, and sam answers a question for `qa` without `--override`
- **THEN** the answer is recorded

#### Scenario: No people configured
- **WHEN** config declares no people, and a person answers a question for `director` without `--override`
- **THEN** the answer is recorded, as a holder's

#### Scenario: An identity nobody lists
- **WHEN** people are configured, nobody lists `bob@example.com`, and bob answers a question for `director` without
  `--override`
- **THEN** it is refused with `question.not-held`, naming the role's holders

### Requirement: An agent can't answer a question
An answer from an identity whose kind is `agent` SHALL be refused with `question.not-a-holder`, naming the role and
saying that, for now, only a person can answer for a role, with or without `--override`, and nothing SHALL be
recorded.

#### Scenario: An agent answering
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe answer <performance> yes --reason "fine"` is run
- **THEN** it is refused with `question.not-a-holder`, saying only a person can answer for a role for now, and the
  question stays open

#### Scenario: An agent overriding
- **WHEN** `TROUPE_ACTOR` is `agent:bot` and `troupe answer <performance> yes --reason "fine" --override` is run
- **THEN** it is refused with `question.not-a-holder`, and the question stays open

### Requirement: troupe's own answer records no holder
troupe's own answer to a question, taken when its deadline passed, SHALL record no `holder`: it says nothing about
holding the role. Status and logs SHALL show it for the role, neither as a holder's nor as an override.

#### Scenario: troupe's answer after the deadline
- **WHEN** a question for `director` whose deadline takes the recommendation passes unanswered, and a person resumes
  the performance
- **THEN** the answer event's lineage names troupe, its payload holds role `director` and no `holder`, and `troupe logs`
  shows the answer by troupe, for director, the recommendation

### Requirement: An ask step's choices are its exits
An ask step whose `next` names exits other than `failed` and `timeout` SHALL have a `choice` answer of one option,
with no `other`, whose labels are exactly those exits, or a `yes-no` answer, whose exits are `yes` and `no`. Anything
else SHALL be refused when the flow is set, merged or swept, naming the step, its exits and its options. Its run
SHALL exit by the answer. An ask step with a plain `next`, or none, MAY take any answer type, and exits `done`.

#### Scenario: Choices as exits
- **WHEN** a person sets the ask step `confirm` with `answer: {type: choice, options: [{label: keep}, {label:
  throw-away}]}` and `next: {keep: land, throw-away: discard}`
- **THEN** config holds it, and the rehearsal shows `confirm`'s exits `keep → land` and `throw-away → discard`

#### Scenario: Exits that aren't the options
- **WHEN** the ask step `confirm`'s options are `keep` and `throw-away`, and its `next` is `{keep: land, drop:
  discard}`
- **THEN** it is refused, naming `flows.post.steps.confirm.next`, its exits `keep` and `drop`, and its options `keep`
  and `throw-away`

#### Scenario: Yes or no
- **WHEN** the ask step `ship` has `answer: {type: yes-no}` and `next: {yes: land, no: discard}`, and ada answers no
- **THEN** its run exits `no`, and the performance ends `rejected`

#### Scenario: A text answer with named exits
- **WHEN** the ask step `notes` has `answer: {type: text}` and `next: {keep: land, drop: discard}`
- **THEN** it is refused, saying an ask step's exits need a choice of one option or a yes-no answer

#### Scenario: A plain next
- **WHEN** the ask step `notes` has `answer: {type: text}` and `next: review`, and is answered
- **THEN** its run exits `done`, and `review` starts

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
