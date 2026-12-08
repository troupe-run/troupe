## ADDED Requirements

### Requirement: The OpenAI runner accepts resume
The openai runner SHALL accept the `resume` capability, offer run start's pausing tools to its model beside the SDK's
file tools, and pause and carry on as the runner contract says.

#### Scenario: Its handshake
- **WHEN** troupe offers `transcript-kinds` and `resume`
- **THEN** the openai runner's answer names both

#### Scenario: Its tools with wait offered
- **WHEN** run start's `pausing` names `wait`
- **THEN** every request offers the model the seven file tools and `wait`

### Requirement: The OpenAI runner writes its whole conversation when it pauses
On a pausing call, the openai runner SHALL carry out the answer's other calls, then write its conversation to run
start's path: every message as it would send it next, apart from the pausing call's result, with the counts it carries
across the run (requests made, for `maxTurns`) and the compaction bookkeeping it needs. It SHALL then send its
`paused` result with the usage of this part of the run.

#### Scenario: Pausing on wait
- **WHEN** the model's answer calls `wait` with `{"for": "15m"}`
- **THEN** the runner writes its conversation, sends a `paused` result naming the call, and makes no further request

### Requirement: The OpenAI runner carries a conversation on
Started with `resume`, the openai runner SHALL read the conversation it wrote, refusing one it can't read, send
`init` and the paused call's `tool_result`, then make its next request with the conversation and a `function_call_output` item for the call holding the
call's result. `maxTurns` SHALL count requests, and `maxTotalTokens` tokens, across every part of the run.

#### Scenario: Carrying on after wait
- **WHEN** the runner is started with `resume` for call `c7` with the wait's output
- **THEN** its next request holds every earlier message unchanged and then a `function_call_output` item for the call `c7` holding that output

#### Scenario: The turn limit across a pause
- **WHEN** `maxTurns` is 3, two requests were made before the pause, and the model calls tools after the resume
- **THEN** the run ends with an error result naming the limit after one more request

#### Scenario: The token budget across a pause
- **WHEN** `maxTotalTokens` is 45, two responses of 15 tokens each came before the pause, and the model calls tools after the resume
- **THEN** the run ends with an error result naming the budget after one more request

#### Scenario: A conversation it can't read
- **WHEN** the runner is started with `resume` naming a file that isn't a conversation it wrote
- **THEN** it answers `run/start` with an error, and sends no event
