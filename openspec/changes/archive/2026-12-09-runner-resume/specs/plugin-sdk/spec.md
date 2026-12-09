## ADDED Requirements

### Requirement: The SDK's types carry the resume contract
The SDK SHALL define the `resume` capability, run start's `pausing` and `resume`, and the `paused` result with its
`pause`, checked against the contract's schemas as its other types are. A `paused` result SHALL carry `pause` and no
`reason`, and only a `paused` result SHALL carry `pause`.

#### Scenario: A paused result with a reason
- **WHEN** a runner builds a result with status `paused` and reason `other`
- **THEN** the SDK refuses it, naming `reason`

#### Scenario: An ok result with a pause
- **WHEN** a runner builds a result with status `ok` and a `pause`
- **THEN** the SDK refuses it, naming `pause`

### Requirement: The SDK's tools take the pausing tools from run start
The SDK's tools, made from a run start, SHALL offer the pausing tools its `pausing` names, each with an input schema
the SDK makes from its declared inputs. A call to one SHALL be parsed with the SDK's value types; a valid call SHALL
come back to the runner as a pause, holding the call id, the tool and its input as given, and record its `tool_call`
event but no `tool_result`.

#### Scenario: A valid wait call
- **WHEN** a runner runs a `wait` call `c7` with `{"for": "15m"}` through the SDK's tools
- **THEN** the SDK records a `tool_call` for `c7` and returns a pause naming `c7`, `wait` and the input

#### Scenario: A pausing tool not offered
- **WHEN** run start has no `pausing`, and a model calls `wait`
- **THEN** the result is an error naming `wait` as unknown, and nothing pauses

### Requirement: The SDK writes and reads a runner's conversation file
The SDK SHALL write a runner's conversation to run start's path, whole or not at all, with the runner's name and a
format version beside the runner's own data, and read it back on resume, refusing a file another runner, or another
format version, wrote, naming what it found.

#### Scenario: Read back what was written
- **WHEN** the Ollama runner writes its conversation and is started again with `resume` naming that file
- **THEN** the SDK gives it back the same data

#### Scenario: Another runner's file
- **WHEN** the OpenAI runner is started with `resume` naming a file the Ollama runner wrote
- **THEN** the SDK refuses it, naming `ollama`, and the runner answers `run/start` with that error

### Requirement: The SDK builds a resumed run's first events
The SDK SHALL give a runner started with `resume` its event numbering from `resume.seq`, and the `tool_result` event
for the paused call, summarising its content as for any call.

#### Scenario: Numbering after a resume
- **WHEN** a runner is started with `resume` naming `seq` 12
- **THEN** the SDK numbers its `init` 12 and the paused call's `tool_result` 13
