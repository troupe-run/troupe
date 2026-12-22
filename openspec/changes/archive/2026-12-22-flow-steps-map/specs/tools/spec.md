# Spec Delta

## MODIFIED Requirements

### Requirement: A tool step's output is its brief
A tool step's end SHALL record its output as its declaration's outputs say, each a typed or shaped value. The next
step SHALL be told it as the step before's brief, naming the step, the tool, its inputs and its output. Its history in
later steps' worktrees SHALL be `.troupe/performance/<seq>-<step id>/`, with `brief.md`, `output.json` (its output as
recorded) and `log.md`, and, for an `ask`, `question.json` (the question as recorded).

#### Scenario: The step after a wait
- **WHEN** the step `pause` waited 10m and the step `review`, performed by reviewer, starts after it
- **THEN** reviewer's direction tells it the step before was `pause`, a `wait` for 10m, when it was due and when it
  carried on

#### Scenario: Reading a wait's output
- **WHEN** the step `review`, run after `write` and `pause`, reads `.troupe/performance/2-pause/output.json`
- **THEN** it reads the wait's output as recorded, its values typed
