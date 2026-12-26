## ADDED Requirements

### Requirement: A person's step reads back who did it
An earlier person's step's `step.json` SHALL have kind `person`, its role as its performer, and, once someone did it,
`person`: who did it (`by`) and whether they hold its role (`holder`). A person's step nobody did by its deadline, and
any other kind of step, SHALL have no `person`.

#### Scenario: A person's step read back
- **WHEN** the step `write`'s second visit reads `.troupe/performance/2-review/step.json` after sam, who holds
  `editor`, did the step `review` for it with the exit `amend`
- **THEN** it reads step `review`, seq 2, kind `person`, performer `editor`, person `{"by": "sam", "holder": true}`,
  empty inputs and outputs, outcome `succeeded` and exit `amend`

#### Scenario: A person's step nobody did by its deadline
- **WHEN** the step `write`'s second visit reads `2-review/step.json` after troupe took `review`'s `timeout` exit
- **THEN** it reads kind `person`, performer `editor` and exit `timeout`, and no `person`

### Requirement: A later step's direction says who did a person's step
A person's step's line in a later step's direction SHALL name its role and who did it, or that nobody did it by its
deadline, with its outcome, its number of files and where its history files are.

#### Scenario: A person's step two steps back
- **WHEN** sam did the step `review` as `editor`, changing `post.md`, and a step after the next one is told its
  direction
- **THEN** its line for `review` reads `review (editor, done by sam), succeeded, 1 file: .troupe/performance/2-review/`

#### Scenario: A person's step nobody did
- **WHEN** troupe took `review`'s `timeout` exit because nobody did it by its deadline
- **THEN** its line for `review` reads `review (editor, nobody by its deadline)`, then its outcome, files and folder

### Requirement: A flow's rehearsal names a person step's holders
A flow's rehearsal SHALL show a person step's performer as a role done by a person who holds it, naming its holders
(or that, with no people configured, anyone may do it), its deadline when it has a `timeout`, and its exits, and SHALL
show no runner, stage, effects or workspace for it.

#### Scenario: Rehearsing a flow with a person step
- **WHEN** a person rehearses `publish`, whose `review` step names the role `editor`, held by ada and sam, with
  `timeout: 1d` and `next: {approve: land, amend: write}`
- **THEN** it shows `review`'s performer `editor (done by a person who holds it: ada, sam)`, `timeout 1d`, and its
  exits `approve → land`, `amend → write`, `failed → ends failed` and `timeout → ends timed-out`, and nothing is
  recorded

### Requirement: A person step's message is the next step's brief
The step after a person step SHALL be told, as the step before's brief, who did it and as which role, the exit they
took, the files their commit changed, and their `--message` in full. The person step's own history SHALL hold the
same.

#### Scenario: Writing again after an amend
- **WHEN** sam does `review` with `--exit amend --message "The intro is too long"` and `write` runs again
- **THEN** `write`'s direction holds, as the step before's brief, that sam did `review` as `editor`, exit `amend`, no
  files changed, and "The intro is too long"

### Requirement: An agent step after a person step builds on the person's commit
A step after a person step SHALL be built on the work so far including the person's commit, as it is on an agent's
work.

#### Scenario: An agent after a person's change
- **WHEN** sam's `review` commit changes `post.md` and exits to `polish`, an agent step
- **THEN** `polish`'s worktree holds `post.md` as sam committed it

## MODIFIED Requirements

### Requirement: Every earlier step reads back the same way, whatever its kind
Each earlier step's history folder SHALL also hold `step.json`: its step id, its `seq`, its kind (`actor`, `tool` or
`person`), its performer (an actor, or a person's step's role) or its tool, its inputs and outputs as typed values as
recorded, its status (its run's outcome and, for an actor's or a person's step, its changes' state) and its exit, when
its run recorded one. Only a tool's step SHALL have inputs, and an actor step's outputs SHALL be those its run
recorded (spec: step-tools).

#### Scenario: An actor step read back
- **WHEN** the step `review` reads `.troupe/performance/1-write/step.json` after the step `write`, performed by writer,
  which declares no outputs, succeeded with changes whose work went on to `review`
- **THEN** it reads step `write`, seq 1, kind `actor`, performer `writer`, empty inputs and outputs, outcome
  `succeeded`, changes `went-on` and exit `done`

#### Scenario: A tool step read back
- **WHEN** the step `review` reads `.troupe/performance/2-pause/step.json` after `pause`, a wait of 0s
- **THEN** it reads step `pause`, seq 2, kind `tool`, tool `wait`, its input `for` and its outputs typed as its run
  recorded them, outcome `succeeded` and exit `done`

#### Scenario: A tool step's folder
- **WHEN** the step `review`, after the wait `pause`, lists `.troupe/performance/2-pause/`
- **THEN** it finds `brief.md`, `step.json`, `output.json` and `log.md`, and no `changes.diff`
