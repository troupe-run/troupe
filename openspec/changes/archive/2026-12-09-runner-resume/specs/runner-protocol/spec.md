## MODIFIED Requirements

### Requirement: The transcript-kinds capability
The host SHALL offer the capability `transcript-kinds` at `initialize`. Capability names SHALL be a closed list in the
contract's schema, whose entries are `transcript-kinds` and `resume`. A runner MAY accept `transcript-kinds`; a runner
that has nothing to label, such as one that passes on an engine's native output, SHALL NOT.

#### Scenario: troupe's offer
- **WHEN** troupe sends `initialize`
- **THEN** its capabilities are `transcript-kinds` and `resume`

#### Scenario: An unknown capability name
- **WHEN** an `initialize` answer names the capability `widgets`
- **THEN** it does not validate against the contract's schema

### Requirement: The result event states what the runner saw
A run that ends on its own SHALL end with exactly one `result` event carrying a status of `ok`, `error` or `paused`, a
message, and where known the number of turns, the duration, token usage and cost. Token usage SHALL be named
counters: input, output, cache-read and cache-write tokens. The runner SHALL set status `error` whenever its engine
reported an error, whatever else the engine reported alongside it.

#### Scenario: Engine reports an error under a success label
- **WHEN** the engine's final record says "success" but also flags an error
- **THEN** the runner's `result` event has status `error`

#### Scenario: No events after the result
- **WHEN** a runner sends any run event after its `result` event
- **THEN** the host treats it as a protocol violation

#### Scenario: An unnamed usage counter
- **WHEN** a `result` event's usage holds a counter other than `inputTokens`, `outputTokens`, `cacheReadTokens` and
  `cacheWriteTokens`
- **THEN** it does not validate against the contract's schema

#### Scenario: A reported cost and an estimate together
- **WHEN** a `result` event carries both `costUsd` and `estimatedCostUsd`
- **THEN** it does not validate against the contract's schema

#### Scenario: An error result says why
- **WHEN** a runner ends a run with status `error` because its engine refused the credential
- **THEN** the `result` event carries `reason` `authentication` alongside its message

## ADDED Requirements

### Requirement: The resume capability says a runner can carry a run on
The host SHALL offer the capability `resume` at `initialize`. A runner that accepts it SHALL be able to pause a run on
a pausing tool's call and to carry the same run on from its conversation when started again. A runner that can't
SHALL NOT accept it.

#### Scenario: A runner that keeps its conversation
- **WHEN** troupe offers `resume` to a runner that holds its conversation and can write it out and read it back
- **THEN** the runner's answer names `resume`

#### Scenario: A runner that can't
- **WHEN** troupe offers `resume` to the Claude Code runner
- **THEN** its answer doesn't name `resume`

### Requirement: Run start offers pausing tools only to a runner that accepted resume
`run/start` SHALL carry `pausing` only when the runner accepted `resume` and the actor is offered pausing tools. It
SHALL hold each tool's name, description and mid-step inputs as its declaration gives them, and the absolute path of
a file, outside the workspace and the scratch directory, that the runner writes its conversation to when it pauses.

#### Scenario: An actor offered wait
- **WHEN** troupe starts a run of an actor that lists `wait`, on a runner that accepted `resume`
- **THEN** run start's `pausing` holds `wait`'s name, description and mid-step input `for`, a duration, and a
  conversation path

#### Scenario: An actor that lists no tools
- **WHEN** troupe starts a run of an actor that lists no tools
- **THEN** run start has no `pausing`

#### Scenario: A runner that didn't accept resume
- **WHEN** troupe would start a run with pausing tools on a runner whose answer didn't name `resume`
- **THEN** the run doesn't start, and it ends `could-not-start` with `runner.cannot-resume`, naming the runner and the
  tools

### Requirement: A paused result names the call it paused on
A runner SHALL pause only on a call to a tool in run start's `pausing`, whose input it found valid, after sending that
call's `tool_call` event. It SHALL write its conversation to the given path, then send a `result` with status
`paused` and `pause` holding the call's id, the tool and its input. A paused result SHALL NOT carry a `reason`.

#### Scenario: Pausing on wait
- **WHEN** a model calls `wait` with `{"for": "15m"}` as call `c7`, offered in `pausing`
- **THEN** the runner sends `tool_call` `c7`, writes its conversation to the given path, and sends a `result` with
  status `paused` and `pause` `{"callId": "c7", "tool": "wait", "input": {"for": "15m"}}`

#### Scenario: A paused result for a tool that wasn't offered
- **WHEN** a runner sends a paused result naming `ask`, which run start's `pausing` didn't hold
- **THEN** the host treats it as a protocol violation

#### Scenario: A paused result with no conversation
- **WHEN** a runner sends a paused result and the conversation file is missing or empty
- **THEN** the host treats it as a protocol violation

### Requirement: Run start can carry a run on from its conversation
`run/start` SHALL carry `resume` when troupe carries a paused run on: the absolute path of the conversation the runner
wrote, the paused call's id and tool, its result's content and whether it's an error, and the `seq` the run's events
carry on from. It SHALL carry the same run id, workspace and scratch directory as the run's start.

#### Scenario: Carrying a wait on
- **WHEN** troupe resumes a run that paused on `wait` call `c7` after its event with `seq` 11
- **THEN** run start's `resume` names the conversation, call `c7`, `wait`, the wait's output as its content, and `seq`
  12

#### Scenario: Resuming on a runner that no longer accepts resume
- **WHEN** troupe resumes a paused run and the runner's answer to `initialize` doesn't name `resume`
- **THEN** troupe sends no `run/start`, and the run ends `failed` with `runner.cannot-resume`, naming the runner

### Requirement: A carried-on run's events continue its numbering
A runner started with `resume` SHALL number its first event `resume.seq`, which SHALL be `init`, then send the paused
call's `tool_result` with its call id, then carry the conversation on. The host SHALL accept that `tool_result`
pairing a `tool_call` from before the pause.

#### Scenario: The first events after a resume
- **WHEN** a runner is started with `resume` naming call `c7` and `seq` 12
- **THEN** its event 12 is `init` and its event 13 is the `tool_result` for `c7`

#### Scenario: Numbering from zero after a resume
- **WHEN** a runner started with `resume` naming `seq` 12 sends an event numbered 0
- **THEN** the host treats it as a protocol violation

### Requirement: A conversation file is the runner's own
The conversation file's format SHALL be the runner's own, and troupe SHALL store it and hand it back unchanged but for
masking the run's credential, never reading it. A runner SHALL refuse, with an error answer to `run/start`, a
conversation it can't read.

#### Scenario: A conversation from another runner
- **WHEN** a runner is started with `resume` whose conversation file isn't in its format
- **THEN** it answers `run/start` with an error saying it can't read the conversation, and sends no event
