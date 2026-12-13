## ADDED Requirements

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
