## ADDED Requirements

### Requirement: A rehearsed wait-for shows what it would ask, and asks nothing
A rehearsal of a flow SHALL show each wait-for step's source, its endpoint with where that came from, the repository
it would ask about (the step's `repo`, or the theatre's `origin` remote), where its credential would be read from
(never its value), and its time limit, or no limit. It SHALL NOT ask the source, nor any tool for a credential.

#### Scenario: A wait-for on the theatre's remote
- **WHEN** a person rehearses a flow whose wait-for step names no `repo`, in a theatre whose `origin` is a GitHub
  repository
- **THEN** the rehearsal shows the source `github`, its endpoint and where it came from, and the `origin` remote as
  the repository, and the source sees no request

### Requirement: A rehearsed wait-for shows the notice its start would carry
When a wait-for's repository can't be named, or its source's settings or credential variable can't be used, a
rehearsal SHALL show the notice the step would fail or pause with when it starts, with that notice's code, and SHALL
NOT be refused for it.

#### Scenario: A wait-for with no repository to ask about
- **WHEN** a person rehearses a flow whose wait-for step names no `repo`, in a theatre with no `origin` remote
- **THEN** the rehearsal shows the step would fail with `wait-for.no-such-pr`, naming `source.no-remote`'s problem
  and fix, and nothing is recorded

#### Scenario: A wait-for whose source setting is malformed
- **WHEN** the source's endpoint variable is set to a value troupe refuses, and a person rehearses the flow
- **THEN** the rehearsal shows the step would pause unchecked with `wait-for.not-checked`, naming the variable's
  problem, and nothing is recorded
