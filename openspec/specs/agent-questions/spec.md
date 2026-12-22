# agent-questions Specification

## Purpose

Capability: `cap:cues`, `cap:escalation`, `cap:actor-runners`

Questions an agent asks mid-step: the call and the recommendation it brings, the role it goes to and its limit, worked
out through the actor and the theatre, and how an answer or the deadline carries the agent on or fails its step.

## Requirements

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

### Requirement: An agent's question goes to a role through the call and config's layers
An agent's question's role SHALL be its call's `to`, else its actor's `questions.to`, else the theatre's
`questions.to`, else `director`, read from config as it was at the performance's start. Each of them SHALL name a
declared role. The recorded question SHALL carry the source: `call`, `actor`, `theatre` or `default`.

#### Scenario: Nothing set anywhere
- **WHEN** an agent's call has no `to`, and neither its actor nor the theatre sets `questions.to`
- **THEN** the question is recorded for `director`, with source `default`

#### Scenario: The actor's role
- **WHEN** an agent's call has no `to`, and its actor sets `questions.to` to `director`
- **THEN** the question is recorded for `director`, with source `actor`

#### Scenario: The actor's declared role
- **WHEN** config declares `qa`, an agent's call has no `to`, and its actor sets `questions.to` to `qa`
- **THEN** the question is recorded for `qa`, with source `actor`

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
- **WHEN** writer, the flow's step `write`, asks and its run pauses
- **THEN** perform writes `troupe: step write: writer called ask: waiting for an answer from director` to standard
  error, and the headline, `troupe question <performance>` and `troupe answer <performance>` to standard output

#### Scenario: Reading it
- **WHEN** a person runs `troupe question <performance>` while writer asks
- **THEN** it shows the brief, the recommendation `drop` with "unused since 0.3", that writer asked it at the step `write`, and
  the command that answers it

#### Scenario: The log
- **WHEN** a person runs `troupe logs` on writer's run after ada answered
- **THEN** it shows writer's `ask` call, the question for director, ada's answer `drop` with "nobody uses it", then
  the carried-on part's events and the end, in that order

### Requirement: An agent's question can be for any declared role
An agent's `ask` call MAY name in `to` any role the theatre declares, as the performance's config declares them,
whether or not anyone holds it. There SHALL be no list of the roles an agent may ask. A call whose `to` names a role
that isn't declared SHALL be an error result naming `to` and every declared role, so the agent can ask again, and
nothing SHALL be paused.

#### Scenario: Asking QA
- **WHEN** config declares `qa` with "Checks behaviour before release", and writer calls `ask` with `to: qa`
- **THEN** writer's run records a pause whose cue holds that question for `qa`, with source `call`

#### Scenario: Asking a role nobody holds
- **WHEN** config declares `ops` and nobody holds it, and an agent calls `ask` with `to: ops`
- **THEN** the run pauses on the question for `ops`

#### Scenario: Asking a role that isn't declared
- **WHEN** config declares `director` and `qa`, and an agent calls `ask` with `to: reviewer`
- **THEN** the call's result is an error naming `to`, `director` and `qa`, and nothing is paused

#### Scenario: Asking again after the error
- **WHEN** an agent's `ask` call with `to: reviewer` was an error, and its next call has `to: qa`
- **THEN** the run pauses on the second call, for `qa`

### Requirement: The ask tool tells the agent what each role is for
The `ask` tool an agent is offered SHALL list every declared role with its description, as the performance's config
declares them, `director`'s built-in description included unless config overrides it, and SHALL say that `to` names
one of them and what a question goes to when it doesn't.

#### Scenario: Two roles declared
- **WHEN** config declares `qa` with "Checks behaviour before release", and an agent is offered `ask`
- **THEN** the tool's description lists `director` with its built-in description and `qa: Checks behaviour before
  release`

#### Scenario: director's description overridden
- **WHEN** config sets `roles.director.description` to "Signs off each release", and an agent is offered `ask`
- **THEN** the tool's description lists `director: Signs off each release`

#### Scenario: A role declared after the performance started
- **WHEN** a performance started with only `director` declared, and a person declares `qa` before its agent's run
  resumes
- **THEN** the resumed run's `ask` lists only `director`, as config was at the performance's start
