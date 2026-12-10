## ADDED Requirements

### Requirement: The theatre, an actor and a flow's actor step take run limits
The theatre (`theatre.runs`), an actor (`actors.<name>.runs`) and a flow's actor step (`steps[i].runs`) SHALL each
take a `runs` group of run limits (spec: run-limits). A tool step SHALL NOT take one. Setting a malformed field, a
field `runs` doesn't take, or `runs` on a tool step SHALL be refused, naming the path and what's valid, never
repeating the value, and recording nothing.

#### Scenario: Setting an actor's run timeout
- **WHEN** a person runs `troupe config set actors.coder.runs.timeout=3h`
- **THEN** config's `actors.coder.runs.timeout` is `3h`, recorded as one change like any other

#### Scenario: Setting the theatre's transcript limit
- **WHEN** a person runs `troupe config set theatre.runs.transcriptMax=2GiB`
- **THEN** config's `theatre.runs.transcriptMax` is `2GiB`

#### Scenario: A tool step can't take run limits
- **WHEN** a flow's `wait` step is set with `runs: {timeout: 1h}`
- **THEN** it's refused, naming the step's `runs` and that only an actor step takes it, and nothing is recorded
