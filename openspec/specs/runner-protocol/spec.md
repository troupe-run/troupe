# runner-protocol Specification

## Purpose

Capability: `cap:actor-runners`, `cap:protocol`

The language-neutral contract between troupe and an actor runner, so that a runner can be written in any language
and troupe can run any actor (Claude Code, a local model, a scripted runner) the same way.

## Requirements

### Requirement: The contract is JSON Schema in the protocol directory
Every message of the runner contract SHALL be defined as JSON Schema (draft 2020-12) in `protocol/`. The schema
SHALL be the source of truth; any language's types for the contract SHALL be checked against it.

#### Scenario: Every message the host sends validates
- **WHEN** the host sends any message to a runner during the conformance suite
- **THEN** the message validates against the contract's schema

#### Scenario: Every message the scripted runner sends validates
- **WHEN** the scripted runner sends any message during its tests
- **THEN** the message validates against the contract's schema

### Requirement: JSON-RPC 2.0 over standard input and output, one message per line
The host and runner SHALL exchange JSON-RPC 2.0 messages over the runner's standard input and standard output,
each message a single line of UTF-8 JSON ended by a line feed. Standard output SHALL carry nothing else. A runner
MAY write diagnostics to standard error.

#### Scenario: Non-protocol output on standard output
- **WHEN** a runner writes a line to standard output that is not a valid JSON-RPC 2.0 message
- **THEN** the host treats it as a protocol violation

#### Scenario: A message larger than 64 KiB
- **WHEN** a runner sends a single message larger than 64 KiB and within the maximum message size
- **THEN** the host receives it whole

### Requirement: Handshake before anything else
The host's first message SHALL be an `initialize` request carrying the protocol versions and the capabilities it
supports. The runner SHALL answer with one of the offered versions, its name and version, and the capabilities it
will use, each one the host offered. A runner that supports none of the offered versions SHALL answer with an
error, and the host SHALL NOT start a run.

#### Scenario: Compatible runner
- **WHEN** the host offers protocol version 0 and the runner supports it
- **THEN** the runner's answer names version 0, the runner's name and version, and its capabilities

#### Scenario: Capability the host didn't offer
- **WHEN** a runner's answer names a capability that was not in the host's offer
- **THEN** the host treats it as a protocol violation and starts no run

#### Scenario: Incompatible runner
- **WHEN** the host offers only versions the runner does not support
- **THEN** the runner answers with an error naming the versions it supports
- **AND** no run is started

### Requirement: One run per runner process
After the handshake, the host SHALL send exactly one `run/start` request. A runner process SHALL serve one run and
then exit. A second `run/start` SHALL be answered with an error.

#### Scenario: Second run on the same process
- **WHEN** the host sends `run/start` to a runner that has already started a run
- **THEN** the runner answers with an error and the first run is unaffected

### Requirement: Run start carries everything the runner may use
The `run/start` request SHALL carry the run id (a UUID in canonical lowercase form), the run's direction (what the
actor is asked to do), the actor's character (who it is) when it has one, the workspace directory, the actor's
declared effects, the run's scratch directory, the runner-specific options as an object, and the limits the runner
must respect, including the maximum size of one event.

#### Scenario: Run start is accepted
- **WHEN** the runner receives a valid `run/start`
- **THEN** it answers with a result acknowledging the run id before it sends any run event

#### Scenario: Run id is not a UUID
- **WHEN** a `run/start` carries a run id that is not a canonical lowercase UUID
- **THEN** it does not validate against the contract's schema

#### Scenario: An actor with no character
- **WHEN** troupe starts a run for an actor that has no character
- **THEN** the `run/start` has no `character` field, rather than a null or an empty string

#### Scenario: Direction and character stay apart
- **WHEN** troupe starts a run for an actor with a character, with a direction
- **THEN** the `run/start` carries each in its own field, unchanged

#### Scenario: Runner-specific options are opaque to the host
- **WHEN** `run/start` carries options for the runner
- **THEN** the host passes them through unchanged and, at run time, does not validate them beyond being a JSON
  object; the runner validates them

#### Scenario: Options checked against the runner's schema
- **WHEN** a `run/start` is validated against the contract together with the runner's published options schema
- **THEN** it validates only if its options match that runner's schema

#### Scenario: Runner refuses options it doesn't understand
- **WHEN** a runner receives a `run/start` whose options include a key it does not define
- **THEN** it answers with an error naming the key, rather than ignoring it

### Requirement: The runner takes direction, character and configuration only from its run start
The runner SHALL use no other source of direction, character or configuration from troupe than the `run/start`
request, apart from the runtime's credential, which it SHALL take only from its environment.

#### Scenario: Nothing reaches the runner outside its run start
- **WHEN** troupe starts a runner for an actor with a character, with a direction and runner-specific options
- **THEN** neither the runner's command line nor its environment holds the direction, the character or any of the
  options' values

#### Scenario: The credential is the one exception
- **WHEN** troupe starts a runner for an actor on a runtime with a credential
- **THEN** its environment holds `TROUPE_RUNTIME_CREDENTIAL`, and its command line holds no part of the runtime

### Requirement: Run start options are an extension point
The contract's schema SHALL mark the `run/start` options as an extension point that the runner's published options
schema fills.

#### Scenario: The contract alone accepts only empty options
- **WHEN** a `run/start` is validated against the contract alone, with no runner's options schema bound
- **THEN** it validates with empty options, and does not validate with any option set

### Requirement: Run events are notifications with a sequence number
The runner SHALL report the run as `run/event` notifications. Each event SHALL carry the run id, a `seq` that
starts at 0 and increases by one with each event, and a `type`. The event types SHALL be `init`, `turn`,
`tool_call`, `tool_result`, `retry`, `context`, `log`, `served_model` and `result`.

#### Scenario: Events are numbered without gaps
- **WHEN** a runner sends events for a run
- **THEN** their `seq` values are 0, 1, 2 and so on, without gaps or repeats

#### Scenario: Gap in the sequence
- **WHEN** the host receives an event whose `seq` is not one more than the previous event's
- **THEN** the host treats it as a protocol violation

### Requirement: The init event comes first
The first run event SHALL be `init`. It SHALL name the runner, its version, the model or engine where there is
one, and the tools available to the actor.

#### Scenario: Init first
- **WHEN** a run starts
- **THEN** the event with `seq` 0 has type `init`

#### Scenario: Another event before init
- **WHEN** a runner's first run event is not `init`
- **THEN** the host treats it as a protocol violation

#### Scenario: Engine detail on init
- **WHEN** a runner's `init` event carries a field the contract doesn't define, such as `native`
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

### Requirement: Tool calls and results are summarised and paired
A `tool_call` event SHALL carry a call id, the tool's name and a summary of its input. A `tool_result` event SHALL
carry the same call id, whether the tool reported an error, and a summary of its output with the output's full
size in bytes. Full inputs and outputs belong in the transcript, not in events.

#### Scenario: Result names its call
- **WHEN** a runner reports a tool result
- **THEN** its call id matches an earlier `tool_call` event in the same run

### Requirement: Retries are reported as they happen
When the actor's engine retries (for example, an API call), or the runner retries a request to its engine itself,
the runner SHALL send a `retry` event carrying the attempt, the maximum attempts when known, the delay before the next
attempt, and a reason from a fixed list: `authentication`, `rate-limit`, `network`, `server` or `other`.

#### Scenario: Authentication retry
- **WHEN** the engine retries because authentication failed
- **THEN** the runner sends a `retry` event with reason `authentication`

#### Scenario: A runner's own retry
- **WHEN** a runner that calls its engine's API itself makes a request again because the connection dropped
- **THEN** it sends a `retry` event with reason `network` before the new attempt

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

### Requirement: Usage's input counters add up to the whole input
A `result` event's `inputTokens` SHALL count the input tokens not counted in `cacheReadTokens` or `cacheWriteTokens`,
so that the three add up to the run's whole input as the engine reported it. A runner SHALL subtract from its engine's
input count whatever that count includes of the cache's reads and writes. The contract's schema SHALL say this in the
descriptions of `usage` and its counters.

#### Scenario: An engine whose input count leaves the cache out
- **WHEN** an engine reports 6 input tokens, 42158 read from its cache and 5737 written to it, its input count not
  including either
- **THEN** the runner's `result` usage is `inputTokens` 6, `cacheReadTokens` 42158 and `cacheWriteTokens` 5737

#### Scenario: An engine whose input count includes the cache
- **WHEN** an engine reports 300 input tokens, of which 100 were read from its cache and 50 written to it
- **THEN** the runner's `result` usage is `inputTokens` 150, `cacheReadTokens` 100 and `cacheWriteTokens` 50

#### Scenario: The schema states the meaning
- **WHEN** a runner's author reads `usage` in the contract's `run-event.schema.json`
- **THEN** `inputTokens`' description says it leaves out the tokens counted in `cacheReadTokens` and
  `cacheWriteTokens`, and `usage`'s description says the three add up to the whole input

### Requirement: A cache counter left out was not reported
A runner SHALL leave out a cache counter it can't report, and SHALL NOT estimate one. Input its engine counted that the
runner can't separate into a cache counter SHALL stay in `inputTokens`.

#### Scenario: Cache writes reported for only some requests
- **WHEN** a run's engine counts cache reads and writes within its input count, reports 100 cache reads over the run,
  reports cache writes for only some of its requests, and counts 300 input tokens in all
- **THEN** the runner's `result` usage is `inputTokens` 200 and `cacheReadTokens` 100, with no `cacheWriteTokens`

#### Scenario: An engine that reports nothing about its cache
- **WHEN** an engine reports 420 input tokens and nothing about a cache
- **THEN** the runner's `result` usage is `inputTokens` 420, with neither cache counter

### Requirement: The native transcript is a separate stream
The runner SHALL send its transcript as `run/transcript` notifications in order: its engine's native output, unchanged,
or with kinds, each record labelled. A runner that holds the conversation SHALL also send each message it adds to it,
verbatim, before the engine's output that follows, and SHALL NOT send re-sent history again. The host SHALL NOT
interpret records, apart from masking the run's credential, which reads a record that is JSON as JSON (spec: run-runtime).

#### Scenario: Native records are kept verbatim
- **WHEN** a runner that doesn't use kinds sends transcript records, in a run with no credential or whose records
  don't hold it
- **THEN** the stored transcript contains exactly those records, in that order, byte for byte

#### Scenario: A runner with its own tool loop
- **WHEN** a runner that runs the tool loop itself sends a tool's output back to its engine
- **THEN** the message holding that output is a transcript record, before the engine's next output

#### Scenario: History sent again
- **WHEN** a runner sends its engine the whole conversation with each request
- **THEN** each message appears in the transcript once

#### Scenario: A record that holds the credential
- **WHEN** a runner sends a transcript record that holds the run's credential
- **THEN** the stored record is the same bytes with the credential masked, and still valid in its own format: a record
  that was JSON text is still JSON text, changed only where it held the credential

### Requirement: Cancel is a request the runner acknowledges
The host SHALL be able to send `run/cancel` at any time after `run/start`. The runner SHALL acknowledge it, stop
the actor, and then exit. A runner MAY send a final `result` with status `error` after a cancel, but the host SHALL
NOT require one.

#### Scenario: Runner honours cancel
- **WHEN** the host sends `run/cancel` during a run
- **THEN** the runner acknowledges it and exits

### Requirement: Runners exit when their input closes
A runner SHALL stop its actor and exit when its standard input reaches end of file, so that a runner never outlives
a host that has gone away.

#### Scenario: Host goes away
- **WHEN** the runner's standard input is closed during a run
- **THEN** the runner stops its actor and exits

### Requirement: Shutdown ends a finished run
After the `result` event, the host SHALL send `shutdown`; the runner SHALL answer it and exit.

#### Scenario: Clean shutdown
- **WHEN** the host sends `shutdown` after the result
- **THEN** the runner answers and exits

### Requirement: Failures use the shared error shape
A JSON-RPC error from a runner SHALL carry, in its `data`, an object that validates against the protocol's error
schema (code, problem, fix, and optionally path and details). Its code SHALL be one of the contract's own error
codes, or one the runner publishes with its details schema.

#### Scenario: Invalid run start
- **WHEN** a runner rejects `run/start` because it is invalid
- **THEN** the error's `data` validates against the protocol's error schema and names what was invalid

#### Scenario: A contract error code
- **WHEN** a runner refuses a request it can't parse, an unknown method, an unsupported version, a second
  `initialize`, a second `run/start` or invalid params
- **THEN** the error's code is the contract's code for that failure, and its details match that code's schema

#### Scenario: A code the runner didn't publish
- **WHEN** a runner's error carries a code that is neither the contract's nor in the runner's published error
  codes
- **THEN** it does not validate against the contract's schema together with the runner's

### Requirement: The contract is not specific to one engine
No required field of the contract SHALL be specific to one engine or vendor. Engine-specific detail SHALL appear
only in the native transcript or in the runner-specific options.

#### Scenario: A runner without a model
- **WHEN** a runner has no model or engine (the scripted runner)
- **THEN** its `init` event is valid without those fields

#### Scenario: Engine records stay in the transcript
- **WHEN** a runner drives an engine that reports records the run events don't model
- **THEN** those records reach troupe only as `run/transcript` records, never inside a run event

### Requirement: A runner publishes schemas for its options and its own error codes
A runner SHALL publish a JSON Schema for its options, and one listing each error code of its own with the schema
of that code's details. Both SHALL pass the protocol's strictness check. A runner with no options SHALL publish a
schema accepting only `{}`.

#### Scenario: The scripted runner's schemas
- **WHEN** the scripted runner's published schemas are checked
- **THEN** they pass the strictness check, its documented options validate against its options schema, and
  options with an unknown key don't

#### Scenario: Options the schema refuses, the runner refuses
- **WHEN** the conformance suite sends a runner options holding a key its published options schema doesn't define
- **THEN** the runner answers `run/start` with an error

### Requirement: A success result matches its method's result schema
A JSON-RPC success response SHALL carry a result that validates against the result schema of one of the
contract's methods: `initialize`, `run/start`, `run/cancel` or `shutdown`.

#### Scenario: A result no method defines
- **WHEN** a runner answers a request with a result object that matches none of the contract's result schemas
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

### Requirement: Version 0 is the draft contract
The contract's version SHALL be 0 until troupe commits to a stable contract, which SHALL be version 1. Version 0 MAY
change in place, with no compatibility promise and no new version number.

#### Scenario: troupe offers the draft
- **WHEN** troupe sends `initialize`
- **THEN** the versions it offers are `[0]`

### Requirement: An error response's id is null only when the request couldn't be read
A runner's error response SHALL carry the failed request's `id`. Its `id` SHALL be `null` only when the request
couldn't be read, as JSON-RPC 2.0 requires. The contract SHALL mark that `null` as an external constraint.

#### Scenario: A request that can't be parsed
- **WHEN** a runner receives a line that isn't valid JSON
- **THEN** it replies with `runner.parse-error` and `"id": null`, and the reply validates against the contract

#### Scenario: A request that can be read
- **WHEN** a runner refuses a request whose `id` it read
- **THEN** its error response carries that `id`

### Requirement: Run start's effects are always explicit
`run/start`'s `effects` SHALL be an object holding all three of `write`, `delete` and `move`, each a list of
workspace-relative patterns, so a read-only actor is sent three empty lists and a runner never has to guess. A
pattern the contract's pattern doesn't accept SHALL make the `run/start` invalid.

#### Scenario: A read-only actor
- **WHEN** troupe starts a run for an actor with no `effects`
- **THEN** the `run/start`'s `effects` is `{"write": [], "delete": [], "move": []}`

#### Scenario: Effects with a list missing
- **WHEN** a `run/start`'s `effects` holds only `write`
- **THEN** it does not validate against the contract's schema

### Requirement: Run start names the run's scratch directory
`run/start`'s `scratch` SHALL be the absolute path of an empty directory, outside the workspace, that the runner and
its engine may use for anything during the run. It SHALL NOT be the workspace or inside it.

#### Scenario: Scratch beside the workspace
- **WHEN** troupe starts a run
- **THEN** its `run/start` carries a `scratch` path that exists, is empty, and is neither the workspace nor inside it

### Requirement: Init says how the runner applies the effects
The `init` event SHALL carry `effects`: `checked` when the runner checks each change its engine asks for against the
declaration before carrying it out, or `translated` when it translates the declaration into its engine's own rules. A
runner that can do neither SHALL NOT conform. An `init` without `effects` SHALL NOT validate wherever troupe reads one:
as a runner sends it, and as troupe records it and reads it back.

#### Scenario: The scripted runner's init
- **WHEN** the scripted runner starts a run
- **THEN** its `init` event's `effects` is `checked`

#### Scenario: An init without it
- **WHEN** a runner's `init` event has no `effects`
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

#### Scenario: A recorded init without it
- **WHEN** a recorded run event, or a logged event in a client message, is an `init` with no `effects`
- **THEN** it doesn't validate against the schema troupe records run events with, and the SDK refuses to read it,
  naming `effects`

### Requirement: A runner refuses a platform it can't run on
A runner that finds, before it acknowledges `run/start`, that what it runs on doesn't meet a requirement of its own
SHALL refuse `run/start` with the contract's `runner.requirement-unmet`. Its details SHALL name the requirement and
what's wanted, and what was found when the runner could find it.

#### Scenario: An engine too old
- **WHEN** a runner that needs its engine at version 0.12.6 or later finds version 0.12.5
- **THEN** it refuses `run/start` with `runner.requirement-unmet`, whose details name the engine, `>= 0.12.6` and
  `0.12.5`, and the error validates against the contract alone

#### Scenario: Nothing found
- **WHEN** a runner can't find out what it requires, such as a version its engine didn't report
- **THEN** its `runner.requirement-unmet` details have no `found`

### Requirement: Run start carries the run's runtime
When an actor names a runtime, `run/start` SHALL carry `runtime`: its `name`, `endpoint` (only when the runtime has
one) and `model` as troupe resolved them, `credential`, `true` when the runner's environment holds the credential and
`false` when the runtime has none, `price` when troupe has a price for the run's model, and `engine` when the
runtime names one (spec: runtimes). It SHALL
NOT carry the credential's value or its variable's name. Without a runtime it is absent.

#### Scenario: A runtime with a credential
- **WHEN** troupe starts a run on the runtime `openai` with the model `gpt-test`, and config has no price for it
- **THEN** `run/start` carries `runtime` with `name` `openai`, the endpoint, `model` `gpt-test` and `credential`
  `true`, and nothing else

#### Scenario: A runtime with a price for the run's model
- **WHEN** troupe starts a run on the runtime `openai` with the model `gpt-test`, and config prices `gpt-test` at 2
  dollars per million input tokens and 8 per million output tokens
- **THEN** `run/start`'s `runtime` carries `price` `{"input": 2, "output": 8}`

#### Scenario: A runtime that names its engine
- **WHEN** troupe starts a run on the built-in runtime `anthropic` with the model `claude-haiku-5-5`
- **THEN** `run/start`'s `runtime` carries `engine` `claude`

#### Scenario: A runtime that names no engine
- **WHEN** troupe starts a run on a runtime whose config names no engine
- **THEN** `run/start`'s `runtime` has no `engine` field, rather than a null

#### Scenario: No runtime
- **WHEN** troupe starts a run for an actor that names no runtime
- **THEN** `run/start` has no `runtime` field, rather than a null

#### Scenario: The value isn't in run start
- **WHEN** a `run/start` with a `runtime` is validated against the contract's schema
- **THEN** the schema has no field for a credential's value or its variable's name

#### Scenario: An in-process runtime
- **WHEN** troupe starts a run on the runtime `mistralrs` with the model `/models/qwen3-0.6b.gguf`
- **THEN** `run/start` carries `runtime` with `name` `mistralrs`, that `model` and `credential` `false`, and no
  `endpoint` field, rather than a null

### Requirement: The credential's value is in the runner's environment as TROUPE_RUNTIME_CREDENTIAL
When `run/start`'s `runtime.credential` is `true`, the runner's environment SHALL hold the credential's value as
`TROUPE_RUNTIME_CREDENTIAL`, and SHALL NOT hold it otherwise. The runner SHALL send it only to the runtime's endpoint,
and SHALL NOT put it in a run event, a transcript record, its standard error or an error.

#### Scenario: The runner finds the key
- **WHEN** troupe starts a run whose `runtime.credential` is `true`
- **THEN** the runner's environment holds `TROUPE_RUNTIME_CREDENTIAL`, and not the variable the runtime's config names

#### Scenario: No credential
- **WHEN** troupe starts a run on `ollama`
- **THEN** the runner's environment has no `TROUPE_RUNTIME_CREDENTIAL`

### Requirement: A reported cost is what the engine reports
A `result`'s `costUsd` SHALL be what the run cost in US dollars as the engine or its service reported it, and SHALL
be absent when it reported none. A runner SHALL NOT put a cost it worked out itself in `costUsd`.

#### Scenario: An engine that reports a cost
- **WHEN** a runner's engine reports that the run cost 0.42 dollars
- **THEN** the `result` carries `costUsd` 0.42 and no `estimatedCostUsd`

### Requirement: An estimated cost is worked out from troupe's price, and marked as one
When the engine reports no cost and `run/start` carries a price, a runner MAY send `estimatedCostUsd`: the run's
usage at that price, in US dollars. It SHALL NOT estimate from a price of its own, or send an estimate without
`run/start`'s price.

#### Scenario: An engine that reports tokens and no price
- **WHEN** a runner's engine reports 1,000,000 input and 500,000 output tokens and no cost, and `run/start`'s price
  is 2 dollars per million input tokens and 8 per million output tokens
- **THEN** the runner's `result` carries `estimatedCostUsd` 6 and no `costUsd`

#### Scenario: No price in run start
- **WHEN** a runner's engine reports no cost and `run/start` carries no price
- **THEN** the `result` carries neither `costUsd` nor `estimatedCostUsd`

### Requirement: A price is in US dollars per million tokens
A price SHALL give US dollars per million tokens for `input` and `output`, each required, and optionally
`cacheRead` and `cacheWrite`, each a number of zero or more. It SHALL hold no other field.

#### Scenario: A price without an output rate
- **WHEN** a `run/start`'s `runtime.price` is `{"input": 2}`
- **THEN** it does not validate against the contract's schema

#### Scenario: A negative rate
- **WHEN** a price's `cacheRead` is `-1`
- **THEN** it does not validate against the contract's schema

### Requirement: An estimate covers every token the run used, or is absent
An estimate SHALL be absent when the usage has no `inputTokens` or `outputTokens`, when a counter the price has a
rate for wasn't reported, or when a counter the price has no rate for holds tokens. It SHALL NOT price one kind of
token at another kind's rate.

#### Scenario: Cache reads with no cache-read rate
- **WHEN** a run's usage has 100 `cacheReadTokens` and its price has no `cacheRead`
- **THEN** the `result` has no `estimatedCostUsd`

#### Scenario: A rate for a counter the engine didn't report
- **WHEN** a run's price has a `cacheWrite` rate and its usage has no `cacheWriteTokens`
- **THEN** the `result` has no `estimatedCostUsd`

#### Scenario: A counter at zero with no rate
- **WHEN** a run's usage has `cacheWriteTokens` 0 and its price has no `cacheWrite`
- **THEN** the estimate is worked out from the other counters

### Requirement: The host drops an estimate it gave no price for
When the run's `run/start` carried no price, the host SHALL record a `result` carrying `estimatedCostUsd` without
it, keep the run's own outcome, and raise the notice `run.estimate-dropped`, naming the runner and saying troupe
gave it no price.

#### Scenario: An estimate with no price given
- **WHEN** a runner whose `run/start` had no `runtime.price` sends an ok `result` with `estimatedCostUsd`
- **THEN** the recorded `result` has no `estimatedCostUsd`, the run succeeds, and a `run.estimate-dropped` notice
  names the runner

#### Scenario: An estimate with a price given
- **WHEN** a runner whose `run/start` carried a price sends a `result` with `estimatedCostUsd`
- **THEN** the host records the `result` as sent, and raises no notice

#### Scenario: An oversized result with an estimate and no price given
- **WHEN** a runner whose `run/start` had no `runtime.price` sends a `result` with `estimatedCostUsd` that is over
  the run's event size
- **THEN** the host stores the result without `estimatedCostUsd`, and the `oversized` event's `ref` holds that result,
  not the line the runner sent

### Requirement: A transcript record can say what kind it is
`run/transcript` SHALL accept an optional `kind`: `sent` for what the runner sent its engine, verbatim; `received`
for what the engine sent back, verbatim; `note` for the runner's own record about the exchange. A record without a
kind is unlabelled: the engine's native output, or a runner's own record when it wasn't offered `transcript-kinds`.
Any other kind SHALL NOT validate against the contract's schema.

#### Scenario: A request body
- **WHEN** a runner that drives an API sends the body of a request it made as a transcript record
- **THEN** the record's kind is `sent` and the record is the body as sent

#### Scenario: An unknown kind
- **WHEN** a `run/transcript` notification carries kind `request`
- **THEN** it does not validate against the contract's schema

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

### Requirement: Kinds are all or nothing in a run
A runner that accepted `transcript-kinds` SHALL give every transcript record of its run a kind, and one that didn't
SHALL give none. The host SHALL treat a record that breaks this as a protocol violation and store nothing for it.

#### Scenario: A record without a kind in a run that uses kinds
- **WHEN** a runner that accepted `transcript-kinds` sends a transcript record with no kind
- **THEN** the host treats it as a protocol violation, and the record isn't stored

#### Scenario: A kind in a run that doesn't use kinds
- **WHEN** a runner that didn't accept `transcript-kinds` sends a transcript record with kind `received`
- **THEN** the host treats it as a protocol violation, and the record isn't stored

### Requirement: A runner offered no kinds sends its records without them
A runner that would label its records, offered no `transcript-kinds` (a host from before the capability), SHALL send
the same records, in the same order, without a kind.

#### Scenario: An older host
- **WHEN** a runner that uses kinds is offered no capabilities
- **THEN** it answers with no capabilities, and its transcript records are the same records without a kind

### Requirement: An error result names one reason from a closed list
A `result` with status `error` SHALL carry a `reason`, one of: `authentication`, `quota`, `rate-limit`, `network`,
`server`, `configuration`, `context-length`, `output-limit`, `refused`, `turn-limit`, `budget`, `cancelled`, `engine`,
`runner` or `other`. A `result` with status `ok` SHALL NOT carry one. A runner's `result` that breaks either rule SHALL
NOT validate, and the host SHALL treat it as a protocol violation.

#### Scenario: An error result without a reason
- **WHEN** a runner sends a `result` with status `error` and no `reason`
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

#### Scenario: A reason off the list
- **WHEN** a runner sends a `result` with status `error` and `reason` `timeout`
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

#### Scenario: An ok result with a reason
- **WHEN** a runner sends a `result` with status `ok` and `reason` `budget`
- **THEN** it does not validate against the contract's schema

### Requirement: A failure the list doesn't name is other
A runner whose run fails for a reason the list has no entry for SHALL report `other`, and its message SHALL say what
happened. A runner SHALL NOT add reasons of its own: the list has no extension point.

#### Scenario: A failure without an entry
- **WHEN** a runner's engine ends a response with a status the runner doesn't know
- **THEN** the `result` has status `error`, `reason` `other`, and a message naming that status

#### Scenario: A runner's own reason
- **WHEN** a runner's published schemas try to add a reason to the list
- **THEN** a `result` carrying that reason still does not validate against the contract's schema

### Requirement: Retries that run out end with the last retry's reason
When a runner ends a run because its retries ran out, the `result`'s reason SHALL be the reason of the last `retry`
event it sent, which is one of the five reasons the two lists share: `authentication`, `rate-limit`, `network`,
`server` or `other`.

#### Scenario: Server errors until the attempts run out
- **WHEN** a runner retries a request answered 503 until its attempts run out
- **THEN** its last `retry` has reason `server`, and its `result` has status `error` and `reason` `server`

#### Scenario: Retries that changed reason
- **WHEN** a runner's first retry is for a dropped connection and its last for a 429
- **THEN** its `result` has `reason` `rate-limit`

### Requirement: A cancelled run's result says it was cancelled
A runner that sends a final `result` after `run/cancel` SHALL give it status `error` and `reason` `cancelled`.

#### Scenario: A result after cancel
- **WHEN** the host cancels a run and the runner sends a final `result`
- **THEN** the `result` has status `error` and `reason` `cancelled`

### Requirement: A recorded result keeps the same rule
troupe SHALL hold the results it records and reads back to the same rule as the ones a runner sends: an `error` result
without a `reason`, a reason off the list, or a reason on an `ok` result SHALL be refused as a malformed record.

#### Scenario: A recorded error result without a reason
- **WHEN** troupe reads back a recorded `result` event with status `error` and no `reason`, as `logs` does
- **THEN** it refuses the record as malformed, naming the result and `reason`

#### Scenario: A run's end holding an error result without a reason
- **WHEN** a `Run.Ended` payload's outcome holds an `error` result with no `reason`
- **THEN** it does not validate against the topic's payload schema

### Requirement: A model other than init's is reported as it answers
A runner SHALL send a `served_model` event, whose `model` is the name the engine or service gave, the first time a
model answers part of the run when that model isn't the one `init` named, before any event reporting that answer.
It SHALL NOT name `init`'s model, or a model already reported in the run. With no model on `init`, every model that
answers is reported once.

#### Scenario: A service answers as a dated snapshot
- **WHEN** `init`'s engine names the model `gpt-6-luna` and the first response says it came from
  `gpt-6-luna-2026-03-05`
- **THEN** the runner sends `served_model` with `model` `gpt-6-luna-2026-03-05` before that response's `turn` or
  `result`

#### Scenario: The same model answers again
- **WHEN** a later response in the same run also came from `gpt-6-luna-2026-03-05`
- **THEN** no second `served_model` is sent

#### Scenario: The model asked for answers
- **WHEN** every response came from the model `init` named
- **THEN** the run has no `served_model` event

#### Scenario: Init named no model
- **WHEN** `init` has no `engine.model` and a response names the model `m-1`
- **THEN** the runner sends `served_model` with `model` `m-1`

### Requirement: A served model's name has a model's shape
A `served_model` event's `model` SHALL be 1 to 256 characters with no control character, the shape of `run/start`'s
`runtime.model`. When the engine or service names a model outside that shape, the runner SHALL send a `log` warning
that says so, with the name cut to fit, and no `served_model` for it.

#### Scenario: A name with a control character
- **WHEN** a response names the model `bad\nname`
- **THEN** the runner sends a `log` at `warning` saying the service named a model troupe can't record, and no
  `served_model`

#### Scenario: An event that breaks the shape
- **WHEN** a runner sends `served_model` with a `model` of 257 characters, or of none
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

### Requirement: A runner may use a maintained client library for its engine
A runner MAY depend on a maintained client library for its engine, and SHOULD prefer one to rebuilding the engine's
protocol by hand. The library SHALL NOT decide anything this contract or the runner's own spec decides; the
requirements that follow name what the runner keeps. The plugin SDK's own dependencies are unchanged (spec:
plugin-sdk).

#### Scenario: A runner with a library
- **WHEN** a runner plugin depends on `troupe-plugin-sdk` and its engine's client library
- **THEN** it is installed through its own extra of `troupe-run` (spec: installation), and every requirement that
  follows applies to it

#### Scenario: A runner without one
- **WHEN** a runner plugin depends only on `troupe-plugin-sdk`
- **THEN** the requirements on a library don't apply to it, and it is in the base install

### Requirement: Retries follow troupe's named limits, not the library's
A runner that uses a client library SHALL turn off the library's own retries, and SHALL retry, back off and honour
`Retry-After` only in its own loop, within its named limits, reporting each retry as this contract requires. Any
timeout or other limit the library applies SHALL be set from one of the runner's named settings, never left to the
library's default.

#### Scenario: A server error retried
- **WHEN** the service answers every request with a 500, and the runner's retry limit is 2
- **THEN** the service receives exactly 3 requests, and the runner sends 2 `retry` events

#### Scenario: A library timeout
- **WHEN** the runner's request timeout setting is 30 seconds
- **THEN** the library is given 30 seconds, and the runner's schemas or docs name the setting and its default

### Requirement: A runner that uses a library follows no redirect and keeps the credential in its header
A runner that uses a client library SHALL NOT follow a redirect, SHALL send the credential only in the header the
service reads it from, and SHALL NOT write the credential to a log, an event, a transcript record or an error, however
the library reports what it did.

#### Scenario: A redirect
- **WHEN** the service answers a request with a 307 to another address
- **THEN** no request reaches the other address, and the run ends with an error naming the redirect

#### Scenario: A library error that quotes the request
- **WHEN** the library raises an error whose text holds the request's headers
- **THEN** no event, transcript record or log line the runner writes holds the credential

### Requirement: A runner that uses a library stops its request on cancel and end of input
On `run/cancel`, or when its standard input closes, a runner that uses a client library SHALL abandon the library's
request in flight and exit within troupe's cancel grace period, whatever the library's own timeouts are.

#### Scenario: Cancel during a held response
- **WHEN** the host cancels a run while the service holds a response open
- **THEN** the service sees its connection closed, and the runner exits within the grace period without a `result`

### Requirement: A library-backed runner's transcript holds what the library exposes
A runner that uses a client library SHALL send, as transcript records in order, each request and each response as the
library exposes them, serialised, rather than necessarily the bytes on the wire: when offered `transcript-kinds`, a
request with kind `sent` and a response with kind `received`. Its design SHALL say what that leaves out compared with
the wire (decision #319).

#### Scenario: A request and its response
- **WHEN** a run offered `transcript-kinds` makes one request through the library and gets one response
- **THEN** its transcript holds a `sent` record of the request as the runner passed it to the library, then a
  `received` record of the response as the library returned it, in order

### Requirement: A runner's dependencies are pinned and licensed compatibly with Apache-2.0
Every package a runner plugin depends on, directly or not, other than troupe's own, SHALL be pinned in the lock file,
and its declared licence SHALL be on troupe's one list of licences, in its permissive or its weak-copyleft tier. A
package with no declared licence, or one on neither tier, SHALL fail the repository's check, naming the package, the
runner, the licence found and the list's file.

#### Scenario: A permissive licence
- **WHEN** a runner depends on a library declared MIT, which depends on one declared BSD-3-Clause
- **THEN** the licence check passes

#### Scenario: A licence not on the list
- **WHEN** a runner's dependency declares GPL-3.0-only
- **THEN** `scripts/check.py` fails, naming the package, the runner, `GPL-3.0-only` and the list's file

#### Scenario: No declared licence
- **WHEN** a runner's dependency declares no licence in its metadata
- **THEN** `scripts/check.py` fails, naming the package and the runner, and saying no licence was found

#### Scenario: Runners with no dependency beyond the SDK
- **WHEN** every runner plugin depends only on `troupe-plugin-sdk`
- **THEN** the licence check passes, having checked no package

### Requirement: A weak-copyleft dependency is used only unmodified, as its own package
A package whose licence is in the list's weak-copyleft tier (MPL-2.0) SHALL be installed from a package index as its
own distribution, never from a git, path or patched source, and no file in this repository SHALL carry that licence's
notice, so none of its files is vendored, copied or patched into troupe's source. Either SHALL fail the repository's
check, naming the package or the file.

#### Scenario: certifi, through an HTTP library
- **WHEN** a runner depends on `httpx`, which depends on `certifi`, declared MPL-2.0 and locked from PyPI
- **THEN** the licence check passes

#### Scenario: A weak-copyleft package from another source
- **WHEN** `certifi` is locked from a git source, or overridden in `[tool.uv.sources]`
- **THEN** `scripts/check.py` fails, naming `certifi`, its source and the weak-copyleft tier

#### Scenario: A copied file
- **WHEN** a tracked file under `packages/`, `plugins/` or `scripts/` carries the MPL-2.0 notice ("This Source Code
  Form is subject to the terms of the Mozilla Public License")
- **THEN** `scripts/check.py` fails, naming the file and saying weak-copyleft code is used only as an unmodified
  dependency

### Requirement: Content lost while the run carries on is a context event
When the actor's engine, or the runner itself, compacts or drops content of the run's conversation and the run
carries on, the runner SHALL send a `context` event at that point, before any event that follows from the reduced
conversation. A `context` event SHALL NOT end the run. A loss that ends the run SHALL be reported by the run's
`result`, not by a `context` event.

#### Scenario: The engine compacts and carries on
- **WHEN** a runner's engine summarises the earlier conversation and goes on working
- **THEN** the runner sends a `context` event before the events of the engine's next turn
- **AND** the run goes on to send further events and a `result`

#### Scenario: A context event after the result
- **WHEN** a runner sends a `context` event after its `result` event
- **THEN** the host treats it as a protocol violation

#### Scenario: A context event before init
- **WHEN** a runner's first run event is a `context` event
- **THEN** the host treats it as a protocol violation

### Requirement: A context event names what happened from a closed list
A `context` event SHALL carry a `kind`: `compacted` when earlier content was summarised, `truncated` when earlier
content was dropped outright, or `other` for a loss neither names. It SHALL carry a `message` saying what happened
in words, which for `other` SHALL name what was lost. A runner SHALL NOT send a kind outside the list.

#### Scenario: Earlier turns summarised
- **WHEN** an engine replaces the earlier conversation with a summary of it
- **THEN** the runner's `context` event has `kind` `compacted`

#### Scenario: Oldest messages dropped
- **WHEN** an engine drops the oldest messages of the conversation without summarising them
- **THEN** the runner's `context` event has `kind` `truncated`

#### Scenario: A kind of the runner's own
- **WHEN** a `context` event's `kind` is `pruned`
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

#### Scenario: A context event without a message
- **WHEN** a `context` event has no `message`
- **THEN** it does not validate against the contract's schema

### Requirement: A context event says who lost the content
A `context` event SHALL carry `by`: `engine` when the engine reduced the conversation on its own, or `runner` when
the runner reduced the conversation it holds and sends to its engine.

#### Scenario: Claude Code compacts
- **WHEN** a runner reports that the engine it drives compacted its own conversation
- **THEN** the `context` event's `by` is `engine`

#### Scenario: The runner compacts its own conversation
- **WHEN** a runner that holds the conversation itself summarises old tool output before its next request
- **THEN** the `context` event's `by` is `runner`

### Requirement: A context event carries the amounts that are known
A `context` event MAY carry `tokensBefore`, `tokensAfter`, `messagesBefore` and `messagesAfter`, each a count of zero
or more of the conversation's tokens or messages before and after the loss. Each SHALL be present only when the
engine or runner knows it, and SHALL otherwise be left out, never sent as null.

#### Scenario: Only the size before is known
- **WHEN** an engine reports how many tokens the conversation held before it compacted, and nothing more
- **THEN** the `context` event carries `tokensBefore` and none of the other three counts

#### Scenario: A runner that counts its own conversation
- **WHEN** a runner that holds the conversation drops messages from it
- **THEN** its `context` event carries `messagesBefore` and `messagesAfter`

#### Scenario: A null count
- **WHEN** a `context` event carries `"tokensAfter": null`
- **THEN** it does not validate against the contract's schema

#### Scenario: A count the contract doesn't define
- **WHEN** a `context` event carries a field the contract doesn't define, such as `turnsBefore`
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

### Requirement: A result says when a retry wasn't safe
A runner that ends a run on a failure it would otherwise have retried, because a retry could repeat something the run
had already done, SHALL say so in the `result`'s `notRetried`, from a closed list with one entry: `side-effect`, a
tool call had already been carried out or answered and a retry could carry it out again. Its message SHALL still say what
happened. A runner SHALL NOT add values of its own.

#### Scenario: A lost connection after a tool call
- **WHEN** a runner whose retry starts the run's conversation again loses its connection after a tool call has run
- **THEN** its `result` has status `error`, `reason` `network` and `notRetried` `side-effect`, and it sends no
  `retry` for that failure

#### Scenario: A value off the list
- **WHEN** a runner sends a `result` with status `error`, `reason` `network` and `notRetried` `unsafe`
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

#### Scenario: Retries that ran out
- **WHEN** a runner retries a request until its attempts run out
- **THEN** its `result` carries the last retry's reason and no `notRetried`

### Requirement: Only a failure a retry can name carries notRetried
A `result` SHALL carry `notRetried` only when its status is `error` and its `reason` is one a `retry` can name:
`authentication`, `rate-limit`, `network`, `server` or `other`. A `result` that breaks this SHALL NOT validate, and
the host SHALL treat it as a protocol violation. Absent, it means the runner retried the failure until its attempts
ran out, or doesn't retry that failure.

#### Scenario: An ok result that says it wasn't retried
- **WHEN** a runner sends a `result` with status `ok` and `notRetried` `side-effect`
- **THEN** it does not validate against the contract's schema

#### Scenario: A reason no retry names
- **WHEN** a runner sends a `result` with status `error`, `reason` `budget` and `notRetried` `side-effect`
- **THEN** it does not validate against the contract's schema, and the host treats it as a protocol violation

#### Scenario: A recorded result keeps the rule
- **WHEN** a `Run.Ended` payload's outcome holds a `result` with status `error`, `reason` `turn-limit` and
  `notRetried` `side-effect`
- **THEN** it does not validate against the topic's payload schema

### Requirement: Run start says whether the run may compact
The `run/start` request SHALL carry `onContextFull`, `fail` or `compact`: the value troupe resolved from the actor and
policy. A runner told `fail` SHALL NOT compact or drop content of the conversation, and SHALL let its engine do
neither. A runner told `compact` MAY, and SHALL report each time with a `context` event.

#### Scenario: Run start without it
- **WHEN** a `run/start` has no `onContextFull`
- **THEN** it does not validate against the contract's schema

#### Scenario: A value off the list
- **WHEN** a `run/start` has `onContextFull` `summarise`
- **THEN** it does not validate against the contract's schema

#### Scenario: A runner told to fail
- **WHEN** a run with `onContextFull` `fail` fills its engine's context
- **THEN** the runner sends no `context` event, and the run ends with an `error` result whose `reason` is
  `context-length`

#### Scenario: A runner with no engine
- **WHEN** the scripted runner receives a `run/start` with `onContextFull` `compact`
- **THEN** it accepts it and plays its script unchanged

### Requirement: A compaction that can't make room ends the run with context-length
When a run told `compact` can't reduce its conversation enough to send its next request, the runner SHALL end the
run with an `error` result whose `reason` is `context-length` and whose message says compaction was on.

#### Scenario: Nothing left to remove
- **WHEN** a run told `compact` has already compacted everything it may, and its next request still doesn't fit
- **THEN** the run ends with `error` and `reason` `context-length`, and the message says compaction found nothing
  more to remove

### Requirement: A second initialize is refused
A runner SHALL answer an `initialize` that comes after a handshake it answered successfully with the contract error
`runner.already-initialized`. The first handshake's answer SHALL stand: the protocol version and the capabilities it
named stay those of the run. An `initialize` after one the runner refused (an unsupported version) is not a second
handshake.

#### Scenario: A second initialize offering different capabilities
- **WHEN** the host sends `initialize` offering `transcript-kinds`, the runner accepts it, the host sends `run/start`
  and then a second `initialize` offering no capabilities
- **THEN** the runner answers the second with an error whose code is `runner.already-initialized`
- **AND** the run's transcript records carry a kind, as the first handshake agreed

#### Scenario: A second initialize before run/start
- **WHEN** the host sends `initialize` twice before `run/start`
- **THEN** the second is refused with `runner.already-initialized`, and a `run/start` after it starts the run

#### Scenario: Initialize again after an unsupported version
- **WHEN** a runner refuses an `initialize` offering only versions it doesn't support, and the host then sends one
  offering a version it does
- **THEN** the runner answers the second `initialize` with the handshake

### Requirement: A message's strings are Unicode text
Every string in a runner's message, keys included, SHALL be Unicode text: it SHALL NOT hold a lone surrogate, even
though JSON can escape one (`\ud800`). A runner with bytes that aren't text SHALL send them as a `base64` transcript
record. The host SHALL treat a lone surrogate as a protocol violation (spec: actor-runners).

#### Scenario: A transcript record holding a lone surrogate
- **WHEN** a runner sends a `run/transcript` record whose JSON string is `"a\ud800b"`
- **THEN** it is a protocol violation

#### Scenario: Bytes that aren't text
- **WHEN** a runner has a record whose bytes aren't UTF-8
- **THEN** it sends that record with encoding `base64`

#### Scenario: An engine's lone surrogate
- **WHEN** a bundled runner's engine sends JSON whose string holds an escaped lone surrogate (`"x\ud800y"`), in an
  answer or an error
- **THEN** each string the runner sends from it holds U+FFFD in its place, and the run carries on to its result
- **AND** before the first event holding U+FFFD (just after `init`, for one in or before `init`) the runner sends a
  `context` event of kind `other`, by `runner`, whose message names where the text was and how many characters were
  replaced

### Requirement: The step-tools capability
The host SHALL offer the capability `step-tools` at `initialize`. A runner that accepts it SHALL offer its agent the
step tools (spec: step-tools): `Steps` on every run, `Output` when run start carries outputs, and `Finish` when run
start carries exits. A runner that can't SHALL NOT accept it.

#### Scenario: A runner that offers the tools
- **WHEN** troupe offers `step-tools` to the Ollama runner
- **THEN** its answer's capabilities include `step-tools`

#### Scenario: A runner that can't
- **WHEN** a runner whose engine can't be given troupe's tools is offered `step-tools`
- **THEN** its answer's capabilities don't include `step-tools`

### Requirement: Run start carries the actor's declared outputs
Run start MAY carry `outputs`: the actor's declared outputs, by name, each a value type declaration with `required`
and an optional `description`, and with them `zone`, the recording machine's zone, which `Output` reads values in.
troupe SHALL send `outputs` exactly when the actor declares outputs and the runner accepted `step-tools`, and `zone`
when it sends `outputs` or offers `ask`, whose recommendation is read in it.

#### Scenario: An actor with outputs
- **WHEN** writer declares `pr`, a number, and its run starts on a runner that accepted `step-tools`
- **THEN** run start's `outputs` holds `pr` with type `number` and `required` true, and its `zone` names the
  machine's zone

#### Scenario: An actor with none
- **WHEN** an actor that declares no outputs, and isn't offered `ask`, starts a run
- **THEN** run start has no `outputs` and no `zone`

#### Scenario: An actor offered ask with no outputs
- **WHEN** an actor that lists `ask` and declares no outputs starts a run on a runner that accepted `resume`
- **THEN** run start has no `outputs`, and its `zone` names the machine's zone

### Requirement: A result carries the outputs set
A result event MAY carry `outputs`: each output the agent set, by name, as a recorded typed value. A runner SHALL
send none when run start carried no `outputs`, and troupe SHALL treat outputs sent then as a protocol violation.

#### Scenario: A result with an output
- **WHEN** an agent set `pr` to 12 and its runner sends its ok result
- **THEN** the result's `outputs` holds `pr` as `{"type": "number", "value": 12}`

#### Scenario: Outputs nobody asked for
- **WHEN** run start carried no `outputs` and the runner's result carries some
- **THEN** troupe treats it as a protocol violation

### Requirement: The step tools' definitions are published
The contract SHALL publish the `Steps`, `Output` and `Finish` tools' names, descriptions and closed input schemas in
the protocol directory, `Finish`'s with `exit` as a name its run start's `exits` narrows to an enum, so a runner
outside this repository offers the same tools as troupe's own.

#### Scenario: The SDK's definitions match
- **WHEN** the SDK's `Steps`, `Output` and `Finish` definitions are compared with the published schema
- **THEN** their input schemas are the published ones, `Finish`'s `exit` narrowed to the run's exits

### Requirement: The resume capability says a runner can carry a run on
The host SHALL offer the capability `resume` at `initialize`. A runner that accepts it SHALL be able to pause a run on
a pausing tool's call and to carry the same run on from its conversation when started again. A runner that can't
SHALL NOT accept it.

#### Scenario: A runner that keeps its conversation
- **WHEN** troupe offers `resume` to a runner that holds its conversation and can write it out and read it back
- **THEN** the runner's answer names `resume`

#### Scenario: A runner whose engine keeps the conversation
- **WHEN** troupe offers `resume` to the Claude Code runner, whose engine keeps the session the runner stores and
  restores
- **THEN** its answer names `resume`

#### Scenario: A runner that can't
- **WHEN** troupe offers `resume` to a runner that can't write its conversation out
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

### Requirement: A pausing tool's shaped input carries its schema
A pausing tool's mid-step input in run start SHALL be typed, with its `value` declaration, or shaped, with the `$id`
of its shape and that shape's JSON Schema in full, with no reference left to resolve. A paused result's `input` SHALL
hold a shaped input as the JSON the model gave.

#### Scenario: ask in run start
- **WHEN** troupe starts a run of an actor that lists `ask`, on a runner that accepted `resume`
- **THEN** run start's `pausing` holds `ask` with `headline`, `answer` and `recommendation` required, each shaped,
  with its schema

#### Scenario: Pausing on ask
- **WHEN** a model's valid `ask` call is call `c3`
- **THEN** the runner's paused result names `c3`, `ask`, and the question's fields as the model gave them

### Requirement: The host re-checks an ask it's paused on
The host SHALL check a paused result naming `ask` as the SDK checks the call, with the roles the run's start offered.
One whose question isn't valid, a `to` naming a role run start didn't offer included, SHALL be a protocol violation,
since a runner pauses only on a call it found valid.

#### Scenario: A runner that paused on a headline alone
- **WHEN** a runner sends a paused result naming `ask` whose input has a headline, an answer and a recommendation,
  and no synopsis or detail
- **THEN** the host treats it as a protocol violation

#### Scenario: A runner that paused on a role it wasn't offered
- **WHEN** run start's `ask` offered `director` and `qa`, and the runner sends a paused result naming `ask` with
  `to: reviewer`
- **THEN** the host treats it as a protocol violation

### Requirement: Run start's ask carries the declared roles
When run start's `pausing` offers `ask`, its `to` input's schema SHALL list exactly the roles the performance's config
declares, by name, as the values `to` may take, and the tool's description SHALL list each of them with its
description. Nothing else SHALL say which roles an agent may ask.

#### Scenario: ask with two roles declared
- **WHEN** config declares `qa` with "Checks behaviour before release", and troupe starts a run of an actor that lists
  `ask` on a runner that accepted `resume`
- **THEN** run start's `ask` has a `to` input whose schema allows `director` and `qa` and nothing else, and a
  description listing `director` with its description and `qa: Checks behaviour before release`

#### Scenario: Only director declared
- **WHEN** config declares no roles, and troupe starts a run that offers `ask`
- **THEN** run start's `ask` has a `to` input whose schema allows `director` alone

### Requirement: Run start carries the step's exits
Run start MAY carry `exits`: the names of the exits the step's agent can choose, two or more, in the order the step
declares them. troupe SHALL send `exits` exactly when the step has more than one exit other than `failed` and
`timeout` and the runner accepted `step-tools`; a step of several exits on a runner that didn't accept it SHALL end
`could-not-start`, naming the runner.

#### Scenario: A step of three exits
- **WHEN** the step `review`, with `next: {approve: land, amend: rewrite, reject: discard}`, starts on a runner that
  accepted `step-tools`
- **THEN** run start's `exits` is `approve`, `amend`, `reject`

#### Scenario: A step of one exit
- **WHEN** the step `write`, with `next: review`, starts
- **THEN** run start has no `exits`

### Requirement: A result carries the exit chosen
A result event MAY carry `exit`: `{exit, reason}`, the last choice its agent made with `Finish` in this part. A runner
SHALL send none when run start carried no `exits`, or when nothing was chosen, and troupe SHALL treat an exit sent
then, or one run start didn't name, as a protocol violation.

#### Scenario: A result with an exit
- **WHEN** an agent chose `amend` with reason "the intro repeats itself" and its runner sends its ok result
- **THEN** the result's `exit` is `{"exit": "amend", "reason": "the intro repeats itself"}`

#### Scenario: An exit nobody offered
- **WHEN** run start carried no `exits` and the runner's result carries one
- **THEN** troupe treats it as a protocol violation
