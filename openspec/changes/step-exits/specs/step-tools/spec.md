## MODIFIED Requirements

### Requirement: troupe's own runners offer the step tools through the SDK
The Anthropic, OpenAI, Ollama and mistral.rs runners SHALL take the `step-tools` capability, offer `Steps`, `Output`
when outputs are declared, and `Finish` when run start carries exits, through the SDK's tools, list them in `init`,
and send the outputs set and the exit chosen with their result. The Claude Code runner SHALL offer the same tools
through its MCP server, and send what was chosen with its result.

#### Scenario: An Ollama run with outputs
- **WHEN** an actor declaring `pr` runs on the Ollama runner and its model calls `Output("pr", 12)`
- **THEN** `init` lists `Steps` and `Output`, and the result carries `pr` as 12

#### Scenario: A Claude Code run choosing an exit
- **WHEN** the step `review`, with exits `approve` and `amend`, runs on the Claude Code runner and its agent calls
  `Finish` with `{exit: approve, reason: "reads well"}`
- **THEN** `init` lists `Finish`, and the result carries the exit `approve` and its reason

## ADDED Requirements

### Requirement: Finish is offered at a step of several exits
A runner that offers the step tools SHALL offer its agent `Finish` when run start carries `exits`, and only then.
`Finish` SHALL take `exit`, one of run start's `exits`, and `reason`, text that isn't blank, and SHALL need no effect
and change no file. Its description SHALL name each exit, and say the call chooses how the step ends and the agent
should still finish its work and end its turn.

#### Scenario: Offered with its exits
- **WHEN** run start carries `exits` `approve`, `amend` and `reject`
- **THEN** the agent is offered `Finish`, whose `exit` is an enum of exactly `approve`, `amend` and `reject`

#### Scenario: Not offered at one exit
- **WHEN** run start carries no `exits`
- **THEN** the agent isn't offered `Finish`

### Requirement: Finish checks its call, and the last choice wins
A `Finish` call whose `exit` isn't one of the step's exits, or whose `reason` is missing or blank, SHALL be an error
result naming the exits it takes, and SHALL choose nothing. A valid call SHALL replace any choice made before it in
the same run part, and its result SHALL say which exit is now chosen.

#### Scenario: An exit the step doesn't have
- **WHEN** an agent calls `Finish` with `{exit: publish, reason: "done"}` at a step whose exits are `approve` and
  `amend`
- **THEN** the call's result is an error naming `approve` and `amend`, and nothing is chosen

#### Scenario: A second call
- **WHEN** an agent calls `Finish` with `approve`, then with `amend`, and its run ends ok
- **THEN** the result carries `amend`

### Requirement: The exit chosen comes from the run's last part
The exit a run takes SHALL be the one chosen in the run part that ends it, as its outputs are: a choice made before a
pause SHALL NOT carry over to the part after it. troupe SHALL check the result's exit at the run's end: an exit run
start didn't offer SHALL fail the run as a protocol violation.

#### Scenario: Chosen before a pause
- **WHEN** an agent calls `Finish` with `approve`, then `ask`, and after the answer ends its turn without calling
  `Finish` again
- **THEN** its run exits `failed` with reason `exit-not-chosen`
