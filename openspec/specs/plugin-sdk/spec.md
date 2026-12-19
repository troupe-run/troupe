# plugin-sdk Specification

## Purpose
Capability: `cap:plugins`, `cap:protocol`

The plugin SDK: one small, framework-free package with the public API that plugins build against, starting with the
runner contract's types and running a model's tool calls. Core takes the contract's types from it too, so they have
one definition, and plugins depend on it instead of on core.

## Requirements

### Requirement: The SDK imports nothing of troupe's
The `troupe-plugin-sdk` package SHALL NOT import `troupe` or any other workspace package. A check SHALL fail the
build when it does, naming the import.

#### Scenario: The SDK imports core
- **WHEN** a module under `packages/troupe-plugin-sdk/` imports `troupe.core`
- **THEN** the import contract check fails, naming the importing module and `troupe.core`

### Requirement: The SDK depends only on the standard library
The SDK's package SHALL declare no dependencies, so a plugin that uses it inherits nothing else. Its API SHALL be
plain functions and immutable values, and SHALL NOT require a plugin to run in a particular way.

#### Scenario: The SDK's declared dependencies
- **WHEN** the repository's check reads `packages/troupe-plugin-sdk/pyproject.toml`
- **THEN** its dependencies are empty, or the check fails naming the dependency and the file

### Requirement: The runner contract's types have one definition
The runner contract's message types, its protocol version and its JSON-RPC error codes SHALL be defined in the SDK
alone. Core and every runner plugin SHALL use the SDK's, and SHALL NOT define their own copy.

#### Scenario: Core and the scripted runner read the same event type
- **WHEN** core's runner host parses a `tool_call` event that the scripted runner sent
- **THEN** both use the SDK's type for it, and neither package defines a `tool_call` type of its own

#### Scenario: A runner plugin's protocol version
- **WHEN** the scripted runner or the Claude Code runner answers `initialize`
- **THEN** the protocol versions it supports are the SDK's

### Requirement: The SDK's types are checked against the contract's schemas
Every runner message type in the SDK SHALL be checked by tests against its schema in `protocol/schemas/runner/`:
what a type writes SHALL validate, and what the schema refuses SHALL fail to parse, naming where.

#### Scenario: A type that drifts from its schema
- **WHEN** a field is added to `run-event.schema.json`'s `tool_result` and not to the SDK's type
- **THEN** the SDK's tests fail, naming the type and the field

#### Scenario: An unknown field
- **WHEN** the SDK parses a `tool_call` event that has a field the schema doesn't define
- **THEN** it raises a protocol error naming the event and the field

### Requirement: Plugins depend on the SDK, never on core
No package under `plugins/` SHALL import `troupe` or another workspace package except the SDK. The import check
SHALL cover every package under `plugins/`, and SHALL fail when one is missing from it.

#### Scenario: A plugin imports core
- **WHEN** code under `plugins/runner-scripted/` imports `troupe.core.runners`
- **THEN** the import contract check fails

#### Scenario: A plugin imports the SDK
- **WHEN** code under `plugins/runner-scripted/` imports `troupe_plugin_sdk`
- **THEN** the import contract check passes

#### Scenario: A new plugin left out of the check
- **WHEN** a package is added under `plugins/` and not named in the import contract
- **THEN** the repository's check fails, naming the plugin and the contract to add it to

### Requirement: The SDK releases at its own version
The SDK SHALL be its own release component, `troupe-plugin-sdk`, with its own changelog and
`troupe-plugin-sdk-v<version>` tag. Core and the plugins SHALL depend on it bare; `troupe-run` SHALL pin it, as it
pins every package, so a tag install resolves it from its tag.

#### Scenario: Only the SDK changed
- **WHEN** the only releasable commit since the last release is a `fix:` that changes `packages/troupe-plugin-sdk/`
- **THEN** the release pull request releases `troupe-plugin-sdk` alone, at its next patch version

#### Scenario: Installed from a bundle tag
- **WHEN** a `troupe-run` tag that pins `troupe-plugin-sdk-v0.1.0` is installed with `--no-sources`
- **THEN** the SDK is installed from the `troupe-plugin-sdk-v0.1.0` tree, for core and for every plugin, and never
  looked up on a package index

### Requirement: The SDK reads the declaration from run start
The SDK SHALL turn a `run/start`'s `effects`, `workspace` and `scratch` into one immutable declaration a runner can
apply, refusing a malformed pattern with a protocol error naming the effect and the pattern. Its patterns SHALL be
the ones the contract's schema accepts, no more and no fewer.

#### Scenario: A run start with write declared
- **WHEN** a runner reads a `run/start` whose `effects.write` is `["out/**"]`
- **THEN** the declaration allows writing `out/a.txt`, not `src/a.txt`, and allows no delete or move

#### Scenario: A malformed pattern in run start
- **WHEN** a runner reads a `run/start` whose `effects.delete` holds `../x`
- **THEN** reading it raises a protocol error naming `delete` and `../x`

### Requirement: Runners plug in their own way of applying the declaration
The SDK SHALL define a framework-free interface for translating a declaration into a runner's own form, and SHALL
give every implementation the same normalised view of it: each effect's patterns as absolute patterns with `/`
between their parts, rooted at the workspace, and the scratch directory, in the same form on every platform. Each
implementation SHALL say which `init` value it reports. The SDK's own tools SHALL be the `checked` implementation.

#### Scenario: A pattern on Windows
- **WHEN** the workspace is `C:\work\theatre` and `write` declares `out/**`
- **THEN** the normalised pattern is `/c/work/theatre/out/**`

#### Scenario: Two runners, one declaration
- **WHEN** the SDK's tools and a runner's own translation are given the same declaration
- **THEN** both see the same normalised patterns and the same scratch directory

### Requirement: The SDK estimates a cost from usage and a price
The SDK SHALL give runners one estimator that takes a run's usage and `run/start`'s price and returns the estimate in
US dollars, rounded to ten decimal places, or nothing when the contract says an estimate is absent (spec:
runner-protocol). Runners that estimate SHALL use it.

#### Scenario: Every counter priced
- **WHEN** the estimator is given 1,000,000 input, 200,000 cache-read, 100,000 cache-write and 500,000 output tokens,
  and rates of 2, 0.5, 2.5 and 8 dollars per million
- **THEN** it returns 6.35

#### Scenario: No usage
- **WHEN** the estimator is given no usage and a price
- **THEN** it returns nothing

#### Scenario: Agrees with the contract on every input
- **WHEN** the estimator is given generated usages and prices, counters and rates each present or absent
- **THEN** it returns nothing exactly when the contract says an estimate is absent, and otherwise a number of zero or
  more equal to the sum of each counter times its rate over a million

### Requirement: The SDK's result type carries the reason
The SDK's result event SHALL carry the reason, typed as the contract's closed list. Building or parsing a result SHALL
refuse an `error` result without a reason and an `ok` result with one, naming the event and `reason`.

#### Scenario: A runner builds an error result without a reason
- **WHEN** a runner builds the SDK's result event with status `error` and no reason
- **THEN** the SDK raises an error naming the result event and `reason`, and nothing is sent

#### Scenario: The host parses an error result without a reason
- **WHEN** the host parses a `result` event with status `error` and no reason
- **THEN** the SDK raises a protocol error naming the result event and `reason`

#### Scenario: An ok result with a reason
- **WHEN** a runner builds the SDK's result event with status `ok` and reason `budget`
- **THEN** the SDK raises an error naming the result event and `reason`

#### Scenario: The reason list matches the schema
- **WHEN** a reason is added to `run-event.schema.json`'s list and not to the SDK's type
- **THEN** the SDK's tests fail, naming the result type and the reason

### Requirement: The SDK never repeats a refused endpoint
When the SDK refuses a message because a field holding an endpoint doesn't match the endpoint pattern, its protocol
error SHALL name the field and say what an endpoint must be, and SHALL hold no part of the value, since the value may
hold user info such as a password. Every runner built on the SDK SHALL refuse it this way without code of its own.

#### Scenario: An endpoint with a password in run start
- **WHEN** the SDK parses a `run/start` whose `runtime.endpoint` is `https://user:<canary>@example.com/v1`
- **THEN** it raises a protocol error naming `runtime.endpoint` and saying an endpoint has no user info, and the error
  holds neither the canary nor `example.com`

#### Scenario: Another pattern-checked field
- **WHEN** the SDK parses a `run/start` whose `runId` isn't a UUID
- **THEN** its error still shows the value, as it does today

### Requirement: The SDK defines which credentials can be sent
The SDK SHALL define, once, which credential values can be sent in a request header: those whose every character is
visible ASCII (`!` to `~`). Core and every runner that sends a credential SHALL refuse one by that definition, each
in its own words, and never show the value.

#### Scenario: A non-ASCII character
- **WHEN** the SDK judges `sk-test-€abcdefgh`
- **THEN** it can't be sent

#### Scenario: Whitespace or a control character
- **WHEN** the SDK judges a value holding a space, a tab, `\r`, `\n` or `\x7f`
- **THEN** it can't be sent

#### Scenario: A typical key
- **WHEN** the SDK judges `sk-test-q7ZxW9pL4vR2`
- **THEN** it can be sent

### Requirement: The SDK builds a context event fitted to the run's limits
The SDK SHALL give a runner one call that builds a `context` event from its kind, who lost the content, a message and
the amounts it knows: numbered by the run's event counter, with the message cut to fit the run's summary limit and
maximum event size, and the unknown amounts left out.

#### Scenario: A compaction with only the size before
- **WHEN** a runner asks the SDK for a `context` event with kind `compacted`, by `engine`, a message and 41000 tokens
  before
- **THEN** the event takes the next `seq` from the run's counter, validates against the contract's schema, and carries
  `tokensBefore` 41000 and no other count

#### Scenario: A message longer than the summary limit
- **WHEN** a runner asks the SDK for a `context` event whose message is larger than the run's summary limit
- **THEN** the event's message is cut on a character boundary to fit, saying how many bytes were left out, and the
  whole event is within the run's maximum event size

#### Scenario: A kind off the list
- **WHEN** a runner asks the SDK for a `context` event whose kind is not `compacted`, `truncated` or `other`
- **THEN** the SDK raises a protocol error naming the kind, and the counter's next `seq` is unchanged

### Requirement: The SDK's result type carries notRetried
The SDK's result event SHALL carry `notRetried`, typed as the contract's closed list. Building or parsing a result
SHALL refuse `notRetried` on an `ok` result, or beside a reason a `retry` can't name, naming the event and
`notRetried`.

#### Scenario: A runner builds an ok result that wasn't retried
- **WHEN** a runner builds the SDK's result event with status `ok` and `notRetried` `side-effect`
- **THEN** the SDK raises an error naming the result event and `notRetried`, and nothing is sent

#### Scenario: The host parses notRetried beside a reason no retry names
- **WHEN** the host parses a `result` event with status `error`, `reason` `budget` and `notRetried` `side-effect`
- **THEN** the SDK raises a protocol error naming the result event and `notRetried`

#### Scenario: The list matches the schema
- **WHEN** a value is added to `run-event.schema.json`'s `notRetried` list and not to the SDK's type
- **THEN** the SDK's tests fail, naming the result type and the value

### Requirement: The SDK chooses which tool results a runner removes
The SDK SHALL give a runner that holds its conversation one call that chooses which tool results to replace with a
stub to bring an estimated size down to a target, oldest first. It SHALL never choose a result of the latest turn,
one already stubbed, or one no larger than its stub, and SHALL choose none when that can't help.

#### Scenario: Oldest first, up to the target
- **WHEN** a runner offers five results of 10 KB each, the last one in the latest turn, with an estimate 25 KB over
  its target
- **THEN** the SDK chooses the first three, in order, and not the fifth

#### Scenario: Only the latest turn's results
- **WHEN** every result a runner offers is in the latest turn
- **THEN** the SDK chooses none

#### Scenario: Any offer
- **WHEN** a property test offers any list of results, estimate and target
- **THEN** the SDK never chooses a protected result, and chooses no more results once the estimate is at or below the
  target

### Requirement: The SDK words the stub that replaces a tool result
The SDK SHALL give the text that replaces a removed tool result, one wording for every runner. It SHALL name the tool,
say the result was removed to make room in the context window, and say to call the tool again if it's still needed.

#### Scenario: A removed Read
- **WHEN** a runner asks the SDK for the stub of a `Read` result
- **THEN** the text names `Read`, says it was removed to make room in the context window, and says to call `Read`
  again if it's still needed

### Requirement: The SDK estimates a conversation's tokens from its bytes
The SDK SHALL estimate a conversation's tokens from its size in bytes at a named default rate, and SHALL calibrate
the rate from the last request whose input tokens the engine reported, using that request's size.

#### Scenario: Before any reported count
- **WHEN** a runner asks for an estimate before any request has been answered
- **THEN** the estimate uses the SDK's named default bytes per token

#### Scenario: After a reported count
- **WHEN** the engine reported 1000 input tokens for a request of 4000 bytes
- **THEN** the SDK estimates a conversation of 8000 bytes as 2000 tokens

### Requirement: The SDK records each lone surrogate a runner replaces
The SDK SHALL give a runner the means to replace each lone surrogate in its engine's text with U+FFFD and to record
it: a `context` event of kind `other`, by `runner`, naming where and how many, sent just before the next event the
run's counter numbers (after `init` at the earliest), one per place. The counter SHALL require, when it is built, the
way to send that event.

#### Scenario: A counter built without a way to record a replacement
- **WHEN** a runner builds the SDK's event counter without saying how to send a `context` event
- **THEN** building it fails at once, naming `send_context`, before any event is numbered

#### Scenario: A replacement recorded before the event that holds it
- **WHEN** a runner numbers a `turn` event whose text holds two lone surrogates, after `init`
- **THEN** a `context` event saying 2 lone surrogates in the turn event's text were replaced with U+FFFD takes the next
  `seq`, and the `turn` event, with U+FFFD in their place, takes the one after it

#### Scenario: Reports for the same place
- **WHEN** a runner reports one replacement in its engine's answer for each of three streamed deltas before its next
  event
- **THEN** one `context` event records all three, before that event

### Requirement: A runner ends its process through the SDK's exit
The plugin SDK SHALL provide `exit_now(code)`, which ends the process at once with `code`, as `os._exit` does, and
every runner in this repository SHALL end its process through it. When coverage.py is already measuring the process,
`exit_now` SHALL first stop it and save what it measured; it SHALL NOT import coverage.py, so outside a coverage run it
is exactly `os._exit` (owner, 2026-11-18).

#### Scenario: Outside a coverage run
- **WHEN** a process that hasn't loaded coverage.py calls `exit_now(3)`
- **THEN** it exits with status 3, runs nothing after the call and no `atexit` hook, and coverage.py is still not loaded

#### Scenario: A runner under coverage
- **WHEN** the scripted runner runs under `coverage run` and ends because its standard input closed
- **THEN** the coverage data holds the runner's lines, the `exit_now` call among them

### Requirement: The SDK parses the runtime's engine
The SDK SHALL parse `run/start`'s `runtime.engine` into its run-start type when present, and leave it absent when
the field is. A value outside the protocol's set of engines SHALL be a protocol error naming `runtime.engine` and the
values it takes. The SDK's set SHALL be the schema's.

#### Scenario: An engine in run start
- **WHEN** the SDK parses a `run/start` whose `runtime.engine` is `lm-studio`
- **THEN** the parsed runtime's engine is `lm-studio`

#### Scenario: No engine
- **WHEN** the SDK parses a `run/start` whose runtime has no `engine`
- **THEN** the parsed runtime has no engine

#### Scenario: An engine the protocol doesn't name
- **WHEN** the SDK parses a `run/start` whose `runtime.engine` is `vllm`
- **THEN** it raises a protocol error naming `runtime.engine` and the engines it takes

#### Scenario: The engine list matches the schema
- **WHEN** an engine is added to `runtime.schema.json`'s set and not to the SDK's
- **THEN** the SDK's tests fail, naming the engine

### Requirement: The source contract's types have one definition
The source contract's message types, its protocol version and its error codes SHALL be defined in the SDK alone, and
core and every source plugin SHALL use the SDK's. The SDK SHALL serve the contract for a source in Python, so the
source writes only its check.

#### Scenario: Core and the GitHub source read the same result type
- **WHEN** core parses the GitHub source's answer to a check
- **THEN** both use the SDK's result type, and neither defines its own

### Requirement: The SDK's source types are checked against the contract's schemas
Every source message type in the SDK SHALL be checked by tests against its schema in `protocol/schemas/source/`: what
a type writes SHALL validate, and each type SHALL have exactly its schema's fields, so a schema that changes fails
the tests until the type follows.

#### Scenario: A field added to the event
- **WHEN** a field is added to `shapes.schema.json`'s event and not to the SDK's type
- **THEN** the SDK's tests fail, naming the type and the field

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

### Requirement: The SDK checks a question as troupe does
The SDK SHALL check a question as asked, with the standard library only, by the rules troupe's question schema
publishes and the rules across its fields, and SHALL check its `to` against the roles its caller gives: for an agent's
call, the roles run start's `ask` offers. troupe SHALL check a flow's `ask` step with the same code, given the roles
config declares, so an agent's question and a flow's are refused for the same problems, worded the same way.

#### Scenario: A headline alone, both ways
- **WHEN** the same question, with a headline and an answer type and no synopsis or detail, is checked as a flow's
  `ask` step and as an agent's call
- **THEN** both are refused for the same problem, the step's naming `with.synopsis` and the call's `synopsis`

#### Scenario: A role that isn't offered, both ways
- **WHEN** config declares `director` and `qa`, and the same question with `to: reviewer` is checked as a flow's `ask`
  step and as an agent's call
- **THEN** both are refused for the same problem, naming the field and the roles `director` and `qa`

#### Scenario: A role that's offered
- **WHEN** run start's `ask` offers `director` and `qa`, and a model's valid `ask` call has `to: qa`
- **THEN** the SDK's tools return a pause on the call

### Requirement: The SDK offers a pausing tool's shaped input with its schema
The SDK SHALL describe a pausing tool's shaped input to the model with the schema run start gives it, and SHALL check
a call to a pausing tool with a shaped input with its own check for that tool. A run start offering a pausing tool
with a shaped input the SDK has no check for SHALL be refused as a protocol error.

#### Scenario: A shaped input the SDK can't check
- **WHEN** a run start's `pausing` offers a tool named `poll` with a shaped input
- **THEN** the SDK refuses the run start, naming `poll` and that it can't check its call
