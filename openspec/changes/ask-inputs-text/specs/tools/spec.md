## ADDED Requirements

### Requirement: A tool step's inputs read as given wherever they're shown
Wherever troupe shows a tool step's inputs or outputs as text (a run's status, a step's brief, the Steps tool and a
rehearsal), each SHALL read the same way, by what it is: a typed value as its value, an answer declaration as its
type, with a choice's option labels, a recommendation as its answer and rationale, a question's detail as its count,
text as itself, and any other shaped data as compact JSON. None SHALL read as `None`.

#### Scenario: An ask's inputs in status
- **WHEN** an ask step's `answer` is a choice of `ship` and `hold` and its `recommendation` is `ship` because "it's
  one line", and a person runs `troupe status` on its run
- **THEN** its tool line shows `answer choice: ship, hold` and `recommendation ship (it's one line)`, and no `None`

#### Scenario: An ask of each answer type
- **WHEN** an ask step's answer is each of the nine types in turn, with a recommendation the type takes
- **THEN** status, the next step's brief and Steps each show the answer's type and the recommendation as given, and
  none shows `None`

#### Scenario: Several labels recommended
- **WHEN** an ask's answer is a choice with `several` and its recommendation is the labels `a` and `b`
- **THEN** it reads `recommendation a, b (<rationale>)`

#### Scenario: Other text recommended
- **WHEN** an ask's answer is a choice that allows other and its recommendation is other text `later`
- **THEN** it reads `recommendation other: "later" (<rationale>)`

### Requirement: An ask's brief says what it asked for
An answered ask's brief SHALL say, before its answer, the type of answer it asked for and, when it had one, the
answer it recommended and why, as the step's inputs read.

#### Scenario: The step after an ask with a recommendation
- **WHEN** step 1 asked for a choice of `ship` and `hold`, recommending `ship` because "it's one line", was answered
  `ship`, and step 2 starts
- **THEN** step 2's direction tells it `It asked for choice: ship, hold, recommending ship (it's one line).`, then
  who answered what

#### Scenario: An ask without a recommendation
- **WHEN** step 1 asked for a yes-no, with no recommendation, and was answered
- **THEN** its brief says `It asked for yes-no.`

## MODIFIED Requirements

### Requirement: Rehearsing a flow shows its tool steps
A rehearsal of a flow SHALL show each tool step with its tool, its step id when it has one, and its inputs as every
surface reads them (an ask's answer as its type, with a choice's options), beside its actor steps, with what the step
would resolve as it starts: an input reference's value, an earlier step's output reference as what it names, an ask's
role and time limit, and a wait-for's source, endpoint, repository and time limit. It SHALL record nothing.

#### Scenario: Rehearsing a flow with a wait
- **WHEN** a person rehearses the flow writer, wait 10m, reviewer
- **THEN** it shows step 2 as `wait` with `for` 10m, and nothing is recorded

#### Scenario: Rehearsing a flow with every cue
- **WHEN** a person rehearses a flow of an actor step with id `build`, a `wait` with id `pause` whose `for` is the
  flow's input `delay`, a `wait-until`, an `ask`, a `wait-for` and a `wait` whose `for` is
  `{step: pause, output: for}`, giving `--input delay=5m`
- **THEN** it shows six steps: the actor's as before, the first wait's id and `for` 5m, the wait-until's `until` and
  zone, the ask's headline, its answer's type, its role and its time limit, the wait-for's source, endpoint,
  repository and time limit, and the last wait's `for` as `from step pause's for`

#### Scenario: Rehearsing an ask with a choice and a recommendation
- **WHEN** a person rehearses a flow whose ask's answer is a choice of `ship` and `hold`, recommending `ship`
- **THEN** its line shows `answer choice: ship, hold` and `recommendation ship (<rationale>)`
