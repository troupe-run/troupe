## MODIFIED Requirements

### Requirement: Answering carries the performance on
Once an answer is accepted, `troupe answer` SHALL record it with the ask run's end: its output is the answer, its
reason, who answered and in which role, and its exit is the option chosen when the step's choices are its exits, else
`done`. It SHALL then go where that exit routes, running the steps after it in the foreground with config as at the
performance's start, or ending it. It SHALL print and exit as `perform` does (0, 1, 4 or 130). An exit that lands
SHALL land any work kept for the end.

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

#### Scenario: An answer that discards
- **WHEN** the ask step `confirm` has `next: {keep: land, throw-away: discard}` and director answers `throw-away`
- **THEN** its run records exit `throw-away`, nothing lands, the performance ends `rejected`, and answer exits 1

## ADDED Requirements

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
