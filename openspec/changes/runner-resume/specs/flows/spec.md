## ADDED Requirements

### Requirement: An actor step can list the tools it's offered mid-step
A flow's actor step MAY have `tools`, a list checked as an actor's is. When it's present, the step's run SHALL be
offered exactly those tools, whatever its actor lists; when it's absent, the actor's list applies. A tool step SHALL
NOT take `tools`.

#### Scenario: A step that adds wait
- **WHEN** a flow's step 1 is `{actor: writer, tools: [wait]}` and `writer` lists no tools
- **THEN** step 1's run is offered `wait`

#### Scenario: A step that takes the actor's tools away
- **WHEN** a flow's step 1 is `{actor: tester, tools: []}` and `tester` lists `[wait]`
- **THEN** step 1's run is offered no pausing tool

#### Scenario: A tool step with tools
- **WHEN** a person sets a flow whose step is `{tool: wait, with: {for: 10m}, tools: [wait]}`
- **THEN** it is refused, saying a tool step takes no `tools`

### Requirement: Flow steps use every tool, whatever an actor lists
A flow's tool steps SHALL be allowed whatever tools any actor lists.

#### Scenario: A wait step between actors that list nothing
- **WHEN** a flow is writer, `wait 10m`, reviewer, and neither actor lists any tool
- **THEN** the flow is set, and its wait step pauses it as any wait step does
