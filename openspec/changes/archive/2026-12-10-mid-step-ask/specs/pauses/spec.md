## ADDED Requirements

### Requirement: An agent's run paused on a question is carried on by its answer
An agent's run paused on an answer cue SHALL be carried on by an answer, recorded on the run, never by a resume
before its deadline. Its next part SHALL start as a resumed part does, with the answer as the call's result, and the
run MAY pause again later.

#### Scenario: Asking, then waiting
- **WHEN** writer asks, ada answers, and writer later calls `wait` in the same run
- **THEN** writer's run records the pause on the question, ada's answer, the carried-on part, then a pause on the
  wait, and a resume carries it on as for any wait

#### Scenario: Resuming a question before its deadline
- **WHEN** writer's question has no limit, and a person runs `troupe resume <performance>`
- **THEN** it is refused with `performance.asking`, naming `troupe question` and `troupe answer`, and nothing is
  recorded

### Requirement: A recommendation that stops fitting as it's recorded fails the run
When an agent's question's recommendation fitted its type when the runner checked it, but no longer fits when troupe
records the question, troupe SHALL end the run `failed` with the `question.no-longer-fits` notice naming the field and
the bounds, and record no question.

#### Scenario: Past midnight between the call and its pause
- **WHEN** an agent's question's answer is a date from today, recommending today, and the day changes between the
  runner's check and troupe's
- **THEN** the run ends `failed` with `question.no-longer-fits`, and no question is recorded
