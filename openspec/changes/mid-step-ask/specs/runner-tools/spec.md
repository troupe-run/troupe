## ADDED Requirements

### Requirement: An ask call is checked whole, as a question, before it pauses
A call to `ask` SHALL be checked as a question is: each field, then the rules across them, with the clock and run
start's zone. A malformed call SHALL be one error result listing every problem, each naming the field and what's
valid, and the run SHALL go on. Only a call that passes SHALL pause the run.

#### Scenario: Two problems at once
- **WHEN** a model calls `ask` with a headline of 130 characters and no synopsis or detail
- **THEN** the result is one error naming `headline` and its form, and that a question needs a synopsis or detail

#### Scenario: A valid ask
- **WHEN** a model calls `ask` with a headline, a synopsis, a choice answer and a recommendation that's one of its
  options
- **THEN** the call pauses the run, and no result is sent until it's carried on

### Requirement: A model is told an ask's inputs in full
The SDK SHALL describe each of `ask`'s inputs to the model with the JSON Schema run start gives it, so a model can
write the question, its answer type and its recommendation without fetching anything.

#### Scenario: ask's answer input
- **WHEN** a runner asks the SDK for its tool definitions for a run start whose `pausing` names `ask`
- **THEN** `ask`'s input schema describes `answer` as one of the answer types, with no reference left unresolved
