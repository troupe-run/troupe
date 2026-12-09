# openai-runner Specification

## Purpose
Capability: `cap:actor-runners`

The OpenAI runner: an actor runner that drives OpenAI's Responses API, or any service that serves it, with troupe's
own tool loop, so the runner contract is tested by a hosted engine that needs a credential, costs money and fails in
a hosted service's ways.

## Requirements

### Requirement: The OpenAI runner is a self-contained plugin
The runner SHALL live in `plugins/runner-openai` with its own package, tests and published schemas, and SHALL import
nothing of troupe's except the plugin SDK. It SHALL identify itself as `openai` in its handshake and its `init`
event.

#### Scenario: Only the SDK is imported
- **WHEN** the import contracts are checked
- **THEN** no module of the runner imports `troupe` or any package of troupe's other than `troupe_plugin_sdk`

#### Scenario: Its name
- **WHEN** the runner answers `initialize`
- **THEN** its name is `openai` and its version is the package's version

### Requirement: The runner speaks the Responses API
The runner SHALL send each request as `POST` to the runtime's endpoint followed by `/responses`, streamed, and SHALL
use no other API. Its `init` event's `engine.name` SHALL be `responses`.

#### Scenario: Where a request goes
- **WHEN** a run's runtime has the endpoint `https://api.openai.com/v1`
- **THEN** each request goes to `https://api.openai.com/v1/responses`, with `stream` true

#### Scenario: Init names the API
- **WHEN** a run starts
- **THEN** its `init` event's `engine.name` is `responses`

### Requirement: The service comes from the run's runtime
The runner SHALL take the endpoint, the model and the credential from the runtime troupe resolves for the run (spec:
runtimes, #278), and from nowhere else. Its options SHALL hold no endpoint, model or credential, and no endpoint or
model SHALL be hard-coded in the runner.

#### Scenario: An endpoint in the options
- **WHEN** a `run/start`'s options hold `endpoint`
- **THEN** `run/start` is refused with `openai.unknown-option`, naming `endpoint`

#### Scenario: A run without a runtime
- **WHEN** a `run/start` carries no runtime
- **THEN** `run/start` is refused with `openai.no-runtime`, whose fix says to name a runtime for the actor

#### Scenario: The runtime's model is asked for
- **WHEN** a run's runtime names the model `small-model`
- **THEN** every request the runner sends asks for `small-model`, and the `init` event's `engine.model` is
  `small-model`

### Requirement: The credential is read from TROUPE_RUNTIME_CREDENTIAL
The runner SHALL read the run's credential only from `TROUPE_RUNTIME_CREDENTIAL`, and only when `run/start`'s
`runtime.credential` is `true`. When the two disagree, it SHALL refuse `run/start` with `openai.credential-mismatch`,
saying which way without the value, and send nothing. A credential holding any character other than visible ASCII
SHALL be refused with `openai.malformed-credential`, naming the variable and never the value.

#### Scenario: A credential run start promises and the environment lacks
- **WHEN** `runtime.credential` is `true` and `TROUPE_RUNTIME_CREDENTIAL` isn't set
- **THEN** `run/start` is refused with `openai.credential-mismatch`, and no request is sent

#### Scenario: A credential run start doesn't mention
- **WHEN** `runtime.credential` is `false` and `TROUPE_RUNTIME_CREDENTIAL` holds a value
- **THEN** `run/start` is refused with `openai.credential-mismatch`, and the error holds no part of the value

#### Scenario: A key read with its line ending
- **WHEN** `TROUPE_RUNTIME_CREDENTIAL` holds a key followed by `\r\n`
- **THEN** `run/start` is refused with `openai.malformed-credential`, the error holds no part of the key, and no
  request is sent

#### Scenario: A key holding a character outside ASCII
- **WHEN** `TROUPE_RUNTIME_CREDENTIAL` holds `sk-test-€abcdefgh`
- **THEN** `run/start` is refused with `openai.malformed-credential`, the error holds no part of the key, and no
  request is sent

### Requirement: The runner's options are closed
`run/start` options SHALL be an object with only `maxTurns` (a positive integer) and `maxTotalTokens` (a positive
integer), each optional. An option the runner doesn't define, or a value of the wrong shape, SHALL be refused with an
error naming it, and no request SHALL be sent.

#### Scenario: An unknown option
- **WHEN** the options hold `troupeConformanceUnknownOption`
- **THEN** `run/start` is refused with `openai.unknown-option`, whose `details.where` names the option

#### Scenario: A malformed value
- **WHEN** `maxTurns` is `0` or `maxTotalTokens` is `"lots"`
- **THEN** `run/start` is refused with `openai.invalid-options`, whose `details.where` names the option and whose fix
  names what is valid

### Requirement: Every run has a turn limit and a token budget
The runner SHALL always limit a run to `maxTurns` requests, a retried request counting once, and SHALL send no request
once the run has used `maxTotalTokens` tokens, the sum of every response's reported input and output tokens. Each
response is counted whole after it arrives, so a run can end above its budget. Each limit SHALL default, when the
options don't set it, to a named setting in one place in the runner.

#### Scenario: The turn limit is reached
- **WHEN** a run with `maxTurns` 3 gets a tool call in each of its first three responses
- **THEN** the runner carries out the third response's calls, sends no fourth request, and ends with an `error`
  result saying the turn limit of 3 was reached

#### Scenario: The token budget is spent
- **WHEN** a run with `maxTotalTokens` 1000 has used 1200 tokens after a response that asks for a tool call
- **THEN** the runner carries out that call, sends no further request, and ends with an `error` result saying the
  token budget of 1000 was spent, with the tokens used

#### Scenario: No limits in the options
- **WHEN** a run starts with empty options
- **THEN** its turn limit and token budget are the runner's named defaults

#### Scenario: A last reply past the budget
- **WHEN** a run with `maxTotalTokens` 1000 gets a reply without a tool call that brings its usage to 1200
- **THEN** the run ends with an `ok` result reporting the 1200 tokens

### Requirement: The character is the instructions and the direction the first input
The first request SHALL carry `instructions` made of the runner's fixed instructions followed by the actor's character
when it has one, and an `input` holding one user message with the direction unchanged.

#### Scenario: An actor with a character
- **WHEN** a run starts with the character `You are terse.` and the direction `Write out/hello.txt`
- **THEN** the first request's `instructions` end with `You are terse.`, and its `input` is one user message whose
  content is `Write out/hello.txt`

#### Scenario: An actor without a character
- **WHEN** a run starts with no character
- **THEN** the `instructions` hold only the runner's fixed instructions

### Requirement: The service is never asked to keep the conversation
Every request SHALL set `store` to `false` and SHALL NOT name a previous response, so the service keeps nothing of the
run and each request carries the whole conversation. Each SHALL ask for reasoning items' encrypted content, so a
reasoning model's earlier reasoning can be sent back.

#### Scenario: A request's storage
- **WHEN** any request is sent
- **THEN** its `store` is `false`, it has no `previous_response_id`, and its `include` holds
  `reasoning.encrypted_content`

### Requirement: The model is offered the SDK's tools
Each request SHALL offer the model the plugin SDK's tool definitions as Responses function tools, each with its name,
description and input schema unchanged and `strict` false, and the `init` event SHALL list the same tools.

#### Scenario: The tools offered
- **WHEN** the first request is sent for an actor that declares no outputs
- **THEN** its `tools` are the SDK's tools for the run, `Read`, `Write`, `Edit`, `Glob`, `Grep`, `Delete`, `Move` and
  `Steps`, in that order, each of type `function` with its `name`, `description`, `parameters` and `strict` false

### Requirement: The runner applies the effects by checking each call
The runner SHALL carry out each tool call the model asks for through the plugin SDK, which checks it against the
actor's declared effects first. Its `init` event's `effects` SHALL be `checked`.

#### Scenario: A write the actor didn't declare
- **WHEN** a read-only actor's model asks to `Write` `out/hello.txt`
- **THEN** the file isn't written, the `tool_result` is an error naming the `write` effect, and the model is sent
  that result

#### Scenario: Init
- **WHEN** a run starts
- **THEN** its `init` event's `effects` is `checked`

### Requirement: Tool calls are carried out in order and answered in the next request
When a response's output holds `function_call` items, the runner SHALL carry them out one at a time in the order the
output gives, and send each call's `tool_call` and `tool_result` events. The next request's `input` SHALL be the
previous request's `input`, then the response's output items unchanged, then one `function_call_output` per call
holding its `call_id` and output.

#### Scenario: Two calls in one response
- **WHEN** a response's output holds a call to `Read` `a.txt` and then one to `Read` `b.txt`
- **THEN** the events are the `tool_call` and `tool_result` for `a.txt`, then those for `b.txt`, and the next
  request's `input` ends with two `function_call_output` items in that order, each naming its call's `call_id`

#### Scenario: Reasoning is sent back as the service gave it
- **WHEN** a response's output holds a `reasoning` item and then a `function_call`
- **THEN** the next request's `input` holds that `reasoning` item, unchanged, before the `function_call`

#### Scenario: A call without a call id
- **WHEN** a response's output holds a `function_call` with no `call_id`
- **THEN** the run ends with an `error` result saying the service sent a tool call it can't be answered for, naming
  the call's tool

### Requirement: A malformed tool call is answered, not fatal
A tool call whose arguments aren't a JSON object, or whose tool isn't one of the SDK's, SHALL be answered with an
error result the model is sent, as the SDK makes it, and the run SHALL go on.

#### Scenario: Arguments that aren't JSON
- **WHEN** a response asks to `Write` with arguments `{"file_path": "a.txt"`
- **THEN** the `tool_result` is an error saying the arguments aren't a JSON object, and the next request carries it

### Requirement: A completed reply without tool calls ends the run
A response with status `completed` and no `function_call` in its output SHALL end the run with an `ok` result whose
message is the text of its output messages.

#### Scenario: The model is done
- **WHEN** a response completes with a message whose text is `Wrote out/hello.txt.` and no function call
- **THEN** a `turn` event for that text is followed by an `ok` result whose message is `Wrote out/hello.txt.`

### Requirement: Assistant text is reported as turns
Each response's output text, when it has any, SHALL be one `turn` event with role `assistant`, sent before the
`tool_call` events of the same response. Reasoning SHALL stay in the transcript only.

#### Scenario: Text and a tool call
- **WHEN** a response's output holds a message `I'll write the file.` and then a call to `Write`
- **THEN** a `turn` with that text comes before the `Write` call's `tool_call`

### Requirement: A refusal ends the run with an error
A response whose output holds a refusal SHALL end the run with an `error` result saying the model refused, holding the
refusal's text. It SHALL NOT be retried.

#### Scenario: A refusal
- **WHEN** a response's output message holds the refusal `I can't help with that.`
- **THEN** the run ends with an `error` result whose message says the model refused and holds `I can't help with
  that.`

### Requirement: An incomplete response ends the run with an error
A response with status `incomplete` SHALL end the run with an `error` result naming its reason: the output limit for
`max_output_tokens`, the service's content filter for `content_filter`, and the reason as given otherwise. A status
the runner doesn't know SHALL end the run with an `error` result naming it.

#### Scenario: The output limit
- **WHEN** a response ends `incomplete` with reason `max_output_tokens`
- **THEN** the run ends with an `error` result saying the response reached the service's output limit

#### Scenario: A content filter
- **WHEN** a response ends `incomplete` with reason `content_filter`
- **THEN** the run ends with an `error` result saying the service's content filter stopped the response

#### Scenario: An unknown status
- **WHEN** a response ends with status `paused`
- **THEN** the run ends with an `error` result naming `paused`

### Requirement: A failed response is retried only when the service's side failed
A response that ends `failed`, or a stream's `error` event, SHALL be retried as a server failure when its error code
is one the runner names in one place as the service's own, and otherwise SHALL end the run with an `error` result
naming the code and the service's message.

#### Scenario: A server error mid-stream
- **WHEN** a response ends `failed` with the code `server_error`
- **THEN** a `retry` event with reason `server` follows, and the request is sent again

#### Scenario: A failure retrying can't fix
- **WHEN** a response ends `failed` with the code `invalid_prompt`
- **THEN** it isn't retried, and the run ends with an `error` result naming `invalid_prompt` and the service's message

### Requirement: Usage is summed into the result
The result SHALL carry the run's usage summed over every response: `outputTokens`; `cacheReadTokens` as the input
tokens read from the service's cache and `cacheWriteTokens` as those written to it, each only when every response
reports it; and `inputTokens` as the input tokens less each cache counter the result carries. When a response reports
no usage, the result SHALL carry no usage and the runner SHALL say so in a `log` warning.

#### Scenario: Two responses with cached input
- **WHEN** one response reports 100 input tokens, 40 of them cached, and 10 output tokens, and a second reports 200
  input tokens, none cached, and 20 output tokens
- **THEN** the result's usage is `inputTokens` 260, `cacheReadTokens` 40 and `outputTokens` 30

#### Scenario: Tokens written to the cache
- **WHEN** a response reports 300 input tokens, 100 of them cached and 50 written to the cache, and 10 output tokens
- **THEN** the result's usage is `inputTokens` 150, `cacheReadTokens` 100, `cacheWriteTokens` 50 and
  `outputTokens` 10

#### Scenario: Cache writes reported by only one of two responses
- **WHEN** one response reports 100 input tokens, 40 of them cached and 20 written to the cache, and 10 output tokens,
  and a second reports 200 input tokens, none cached, no count of tokens written to the cache, and 20 output tokens
- **THEN** the result's usage is `inputTokens` 260, `cacheReadTokens` 40 and `outputTokens` 30, with no
  `cacheWriteTokens`

#### Scenario: Cached tokens reported by only one of two responses
- **WHEN** one response reports 100 input tokens, 40 of them cached, and 10 output tokens, and a second reports 200
  input tokens, no count of cached tokens, and 20 output tokens
- **THEN** the result's usage is `inputTokens` 300 and `outputTokens` 30, with no `cacheReadTokens`

#### Scenario: Cache writes reported but cached tokens not
- **WHEN** a response reports 300 input tokens, 50 of them written to the cache, no count of cached tokens, and 10
  output tokens
- **THEN** the result's usage is `inputTokens` 250, `cacheWriteTokens` 50 and `outputTokens` 10, with no
  `cacheReadTokens`

#### Scenario: A cached count that isn't a whole number of tokens
- **WHEN** a response reports 300 input tokens, its count of cached tokens as `-1` or as the string `"40"`, and 10
  output tokens
- **THEN** the result's usage is `inputTokens` 300 and `outputTokens` 10, with no `cacheReadTokens`

#### Scenario: A service that reports nothing about its cache
- **WHEN** a response reports 420 input tokens and 10 output tokens, with no input token details
- **THEN** the result's usage is `inputTokens` 420 and `outputTokens` 10, with neither cache counter

#### Scenario: A service that reports no usage
- **WHEN** a response completes without usage
- **THEN** a `log` warning says the service reported no usage, so only the turn limit bounds the run, and the result
  has no `usage`

### Requirement: Cost is reported only as the service reports it
The result's `costUsd` SHALL be the sum of the costs the service reports in its responses' usage, and SHALL be absent
when any response reports none. The runner SHALL put no cost of its own in `costUsd`.

#### Scenario: A service that reports no cost
- **WHEN** every response's usage has token counts and no cost
- **THEN** the result has no `costUsd`

#### Scenario: A service that reports a cost
- **WHEN** two responses' usage report costs of 0.001 and 0.002
- **THEN** the result's `costUsd` is 0.003, and the result has no `estimatedCostUsd`

### Requirement: The credential goes only in the Authorization header
When the runtime has a credential, the runner SHALL send it as `Authorization: Bearer <credential>` on each request to
the runtime's endpoint, and nowhere else. It SHALL NOT appear in any run event, transcript record, log, error or
standard error output.

#### Scenario: A known credential is nowhere troupe can see
- **WHEN** a run with the credential `sk-canary-0123456789` ends in each way the fake endpoint can make it end
- **THEN** the fake endpoint received it in each request's `Authorization` header, and no event, transcript record,
  error or standard error line holds `sk-canary-0123456789`

#### Scenario: A runtime without a credential
- **WHEN** a run's runtime has no credential
- **THEN** its requests carry no `Authorization` header

### Requirement: A service's echo of the credential is masked
Where a service's response repeats the credential, whole or with part of it masked, the runner SHALL replace it with
`[credential]` in everything it sends troupe, the transcript included, before sending it.

#### Scenario: A 401 that quotes part of the key
- **WHEN** the run's credential is `sk-canary-0123456789` and a 401's message reads `Incorrect API key provided:
  sk-cana*********6789`
- **THEN** the result's message and the transcript's record of that body read `Incorrect API key provided:
  [credential]`

### Requirement: A credential never travels in the clear
The runner SHALL refuse a `run/start` whose runtime has a credential and an `http` endpoint whose host isn't a
loopback address, with `openai.insecure-endpoint` naming the endpoint, and send nothing.

#### Scenario: Plain HTTP to another host
- **WHEN** a run's runtime has a credential and the endpoint `http://models.example.com/v1`
- **THEN** `run/start` is refused with `openai.insecure-endpoint`, and no request is sent

#### Scenario: Plain HTTP to this machine
- **WHEN** a run's runtime has a credential and the endpoint `http://127.0.0.1:11434/v1`
- **THEN** the run starts and its requests go to that endpoint

### Requirement: Redirects are never followed
A response that redirects SHALL NOT be followed. The run SHALL end with an `error` result naming the status and the
location it pointed to, so neither the credential nor the conversation is sent anywhere the runtime didn't name.

#### Scenario: A redirect to another host
- **WHEN** the endpoint answers 307 with `Location: https://elsewhere.example/v1/responses`
- **THEN** no request reaches `elsewhere.example`, and the run ends with an `error` result naming 307 and that
  location

### Requirement: Transient failures are retried and reported
A request that fails with a rate limit (429), a server error (500 or above), a network error or a timeout SHALL be
retried up to the runner's named maximum attempts, with a growing delay, each retry reported first as a `retry` event
with reason `rate-limit`, `server` or `network`. A server error's `Retry-After` SHALL set its delay, up to the runner's
named maximum delay. When the attempts run out, the run SHALL end with an `error` result.

#### Scenario: A server error, then success
- **WHEN** the first request is answered 503 and the second succeeds
- **THEN** a `retry` event with attempt 1, reason `server` and the delay comes before the second request, and the run
  goes on

#### Scenario: Retries run out
- **WHEN** every attempt is answered 500
- **THEN** after the last attempt the run ends with an `error` result naming the status and the attempts made

#### Scenario: A server error asking a long wait
- **WHEN** a request is answered 503 with `Retry-After: 120`
- **THEN** the `retry` event has reason `server` and the runner's maximum delay, and the request is sent again

### Requirement: A rate limit's Retry-After is honoured within a named cap
When a 429 response carries `Retry-After`, the retry's delay SHALL be that value. When it is longer than the runner's
named maximum delay, the run SHALL end with an `error` result naming the wait asked for, rather than waiting it out.

#### Scenario: A short wait
- **WHEN** a request is answered 429 with `Retry-After: 2`
- **THEN** the `retry` event has reason `rate-limit` and `delayMs` 2000

#### Scenario: A wait longer than the cap
- **WHEN** a request is answered 429 with `Retry-After` an hour
- **THEN** the run ends with an `error` result naming the hour asked for and the cap

### Requirement: Failures retrying can't fix end the run at once
An authentication failure (401 or 403), a quota error, a context-length error and any other client error SHALL NOT be
retried. The run SHALL end with an `error` result naming the status and the service's own message.

#### Scenario: A rejected credential
- **WHEN** the first request is answered 401 with the message `Incorrect API key provided`
- **THEN** no request is retried, and the run ends with an `error` result saying the service refused the credential,
  holding `Incorrect API key provided`

#### Scenario: Out of quota
- **WHEN** a request is answered 429 with the error code `insufficient_quota`
- **THEN** it isn't retried, and the run ends with an `error` result saying the account is out of quota

#### Scenario: Nothing at the endpoint's path
- **WHEN** a request is answered 404 without OpenAI's error shape
- **THEN** the run ends with an `error` result naming the URL it was sent to, and saying the runtime's endpoint must
  be the base URL its Responses API is served under, often ending in `/v1`

#### Scenario: The context is too long
- **WHEN** a request is answered 400 with the error code `context_length_exceeded`
- **THEN** it isn't retried, and the run ends with an `error` result saying the conversation is longer than the
  model's context

### Requirement: A broken stream is retried as a network failure
A response stream cut short SHALL be dropped whole, including any tool calls it had begun, and the request retried as
a network failure. A stream is cut short when it ends before a final event (`response.completed`,
`response.incomplete`, `response.failed` or `error`) has arrived with its blank line, breaks, holds bytes that aren't
UTF-8, or goes silent for the runner's named stream timeout.

#### Scenario: The connection drops mid-response
- **WHEN** a response's stream stops after half a tool call's arguments
- **THEN** no `tool_call` event is sent for it, a `retry` with reason `network` follows, and the retried response is
  used instead

#### Scenario: The stream goes quiet
- **WHEN** a response sends nothing for longer than the stream timeout
- **THEN** the request is abandoned and retried, with a `retry` event with reason `network`

#### Scenario: The stream ends inside an event
- **WHEN** a response's stream ends after a `data:` line holding the first half of a `response.completed` event's
  JSON, with no blank line after it
- **THEN** a `retry` with reason `network` follows, and the retried response is used instead

#### Scenario: The stream ends before a final event's blank line
- **WHEN** a response's stream ends after a `data:` line holding a whole `response.completed` event, with no blank
  line after it
- **THEN** a `retry` with reason `network` follows, and the retried response is used instead

#### Scenario: Bytes that aren't UTF-8
- **WHEN** a line of a response's stream holds the byte `0xff`
- **THEN** a `retry` with reason `network` follows

### Requirement: Summaries fit below the event limit
Each `turn` text, `inputSummary`, `outputSummary` and result or log message SHALL be cut, on a UTF-8 boundary, so that
the event serialises within `limits.eventMaxBytes` and the runner's summary limit. A cut summary SHALL end by saying
how many bytes were left out.

#### Scenario: A long final reply
- **WHEN** the final response's text is 1 MiB and `eventMaxBytes` is 65536
- **THEN** the `turn` and `result` events each serialise within 65536 bytes, and each ends by naming the bytes left
  out

### Requirement: Cancel and end of input stop the request in flight
On `run/cancel`, or when its standard input closes, the runner SHALL abandon any request in flight, carry out no further
tool call, send no further request, and exit within troupe's cancel grace period, whatever the library's timeouts
are. After a cancel it SHALL send no `result`.

#### Scenario: Cancel during a slow response
- **WHEN** the host cancels a run while the fake endpoint is holding a response open
- **THEN** the runner acknowledges the cancel, the endpoint sees its connection closed, and the runner exits within
  the grace without a `result`

#### Scenario: A stop between tool calls
- **WHEN** the run is stopped after the first of a response's two tool calls is carried out
- **THEN** the second isn't carried out, and no further request is sent

### Requirement: The runner publishes its schemas
The runner SHALL publish its options schema and its error codes' schema, each passing the protocol's strictness
check. Its error codes SHALL include `openai.unknown-option`, `openai.invalid-options`, `openai.no-runtime`,
`openai.insecure-endpoint` and `openai.credential-mismatch`.

#### Scenario: The schemas pass the strictness check
- **WHEN** the protocol's strictness check runs over the runner's published schemas
- **THEN** both pass, and each documented option validates against the options schema

### Requirement: The runner conforms to the contract
The runner, pointed at a fake endpoint, SHALL pass troupe's runner conformance suite.

#### Scenario: The conformance suite
- **WHEN** the conformance suite runs against the runner with a runtime naming the fake endpoint
- **THEN** every check passes

### Requirement: Fixtures pair service output with protocol events
Each fixture SHALL hold a service's responses for one run, its provenance, and the run events and outcome they map
to. Responses SHALL be recorded from a real service where it can be made to give them, and otherwise derived from a
recorded one or built from the service's documented shape, and the provenance SHALL say which. A test SHALL replay
each fixture through the fake endpoint.

#### Scenario: Replaying a fixture
- **WHEN** a fixture's recorded responses are replayed through the fake endpoint
- **THEN** the runner sends exactly the fixture's expected events, and the host derives its expected outcome

#### Scenario: The fixtures there are
- **WHEN** the fixtures are listed
- **THEN** there is at least a run with tool calls that succeeds against OpenAI and one against local Ollama, a
  rejected credential, a rate limit, a server error, a broken stream, an incomplete response, a refusal and a response
  finished in the wrong shape, and each names its service and whether it was recorded, derived or built

#### Scenario: A fixture built from documentation
- **WHEN** a fixture's responses weren't recorded
- **THEN** its provenance names what it was derived from, or the documentation page its shape was built from

### Requirement: Fixtures hold no secrets
No committed fixture SHALL contain a credential, an account or organisation id, or a host path outside the fixture.

#### Scenario: A secret in a fixture
- **WHEN** a fixture contains a string matching a credential pattern or the capturing host's home path
- **THEN** the fixture test fails, naming the fixture and the line

### Requirement: Failure fixtures are captured without a real credential
The capture tool SHALL capture every fixture it can without a working credential: against a local server that serves
the Responses API, or against the real service with a deliberately invalid key. Only a fixture that needs a working
credential SHALL use one, and the owner captures it.

#### Scenario: A rejected credential fixture
- **WHEN** the capture tool captures the rejected-credential fixture
- **THEN** it sends a deliberately invalid key, and the fixture's provenance says no working credential was used

### Requirement: A live test runs a real service only when asked
An opt-in test SHALL run the runner against a real service. It SHALL run only when `TROUPE_LIVE_OPENAI` is `1`,
never in CI, with a model pinned in one place and a small token budget and turn limit. It SHALL name the endpoint and
model it used.

#### Scenario: Not asked
- **WHEN** the test suite runs without `TROUPE_LIVE_OPENAI`
- **THEN** the live test is skipped, saying how to run it

#### Scenario: A live run
- **WHEN** the owner runs it with `TROUPE_LIVE_OPENAI=1` and a runtime with a working credential
- **THEN** a run that writes and reads back a file ends `succeeded` within its token budget, and the file holds what
  was asked

### Requirement: A response finished in the wrong shape ends the run
A response the service finished but the runner can't read SHALL end the run at once with an `error` result saying
the service's response can't be read and naming what was wrong, and SHALL NOT be retried. No tool call from it SHALL
be carried out. An event is finished when its blank line arrived.

#### Scenario: Tool-call arguments sent as an object
- **WHEN** a response's `response.completed` event holds a `function_call` whose `arguments` is a JSON object rather
  than text
- **THEN** no `retry` event is sent and no `tool_call` event is sent, and the run ends with an `error` result saying
  the response can't be read because the tool call's arguments aren't text

#### Scenario: An event that isn't JSON
- **WHEN** a response's stream holds the line `data: not json` followed by a blank line
- **THEN** no `retry` event is sent, and the run ends with an `error` result saying an event in the response isn't
  JSON, quoting its start

#### Scenario: Output that isn't a list
- **WHEN** a response's `response.completed` event holds an `output` that is a number
- **THEN** the request is sent once, and the run ends with an `error` result saying the response's output isn't a
  list

### Requirement: A successful answer that isn't a stream ends the run
A 2xx response whose `Content-Type` is present and isn't `text/event-stream` SHALL end the run at once with an
`error` result naming the status and the content type, and holding the service's message when the body is in
OpenAI's error shape, or else the start of the body. It SHALL NOT be retried. A 2xx response with no `Content-Type`
SHALL be read as a stream.

#### Scenario: A plain JSON body
- **WHEN** a request is answered 200 with `Content-Type: application/json` and a JSON response object
- **THEN** no `retry` event is sent, and the run ends with an `error` result naming 200 and `application/json`, and
  saying the runner asked for a stream

#### Scenario: A stream's content type with parameters
- **WHEN** a request is answered 200 with `Content-Type: text/event-stream; charset=utf-8` and a well-formed stream
- **THEN** the stream is read and the run goes on

#### Scenario: No content type
- **WHEN** a request is answered 200 with no `Content-Type` and a well-formed stream
- **THEN** the stream is read and the run goes on

### Requirement: A wrong-shaped response's usage is counted
When a final event ends the run for its shape and its response's `usage` can still be read, the result's usage, and
its cost when the service reports one, SHALL include that response's, as they include every other response's.

#### Scenario: Readable usage beside unreadable output
- **WHEN** a run's first response asks for a tool call and reports 100 input and 10 output tokens, and its second
  response's output isn't a list and its usage reports 200 input and 20 output tokens
- **THEN** the run ends with an `error` result whose usage has `inputTokens` 300 and `outputTokens` 30

### Requirement: Cost is estimated from troupe's price when the service reports none
When the result has no `costUsd` and `run/start`'s runtime carries a price, the result SHALL carry the run's summed
usage at that price as `estimatedCostUsd`, worked out by the plugin SDK's estimator, or none when the estimator
gives none.

#### Scenario: OpenAI with a price
- **WHEN** a run's responses report 260 input, 40 cache-read and 30 output tokens and no cost, and `run/start`'s
  price is 2 dollars per million input tokens, 0.5 per million cache reads and 8 per million output tokens
- **THEN** the result's `estimatedCostUsd` is 0.00078, and it has no `costUsd`

#### Scenario: OpenAI without a price
- **WHEN** a run's responses report token counts and no cost, and `run/start` carries no price
- **THEN** the result has neither `costUsd` nor `estimatedCostUsd`

#### Scenario: Cache reads the price doesn't cover
- **WHEN** a run's usage has cache-read tokens and `run/start`'s price has no `cacheRead`
- **THEN** the result has no `estimatedCostUsd`

#### Scenario: No usage reported
- **WHEN** a response completes without usage, and `run/start` carries a price
- **THEN** the result has no `estimatedCostUsd`

### Requirement: The OpenAI runner uses transcript kinds
The runner SHALL accept `transcript-kinds` when troupe offers it, and otherwise SHALL send the same records without a
kind, as the contract says.

#### Scenario: troupe offers kinds
- **WHEN** troupe's `initialize` offers `transcript-kinds`
- **THEN** the runner's answer names `transcript-kinds`, and every transcript record it sends has a kind

#### Scenario: No capability offered
- **WHEN** `initialize` offers no capabilities
- **THEN** the runner answers with none, and sends the same transcript records with no kind

### Requirement: Each failure reports its reason
Every `error` result the OpenAI runner sends SHALL carry the reason its failure maps to, from one table in the runner:
a refused credential `authentication`, out of quota `quota`, a too-long `Retry-After` `rate-limit`, a context-length
error `context-length`, a refusal or content filter `refused`, the output limit `output-limit`, the turn limit
`turn-limit`, the token budget `budget`, and retries run out the last retry's reason.

#### Scenario: A rejected credential
- **WHEN** the first request is answered 401
- **THEN** the run ends with an `error` result with `reason` `authentication`

#### Scenario: Out of quota
- **WHEN** a request is answered 429 with the error code `insufficient_quota`
- **THEN** the `result` has `reason` `quota`

#### Scenario: A wait longer than the cap
- **WHEN** a request is answered 429 with `Retry-After` an hour
- **THEN** the `result` has `reason` `rate-limit`

#### Scenario: The context is too long
- **WHEN** a request is answered 400 with the error code `context_length_exceeded`
- **THEN** the `result` has `reason` `context-length`

#### Scenario: A refusal
- **WHEN** a response's output message holds a refusal
- **THEN** the `result` has `reason` `refused`

#### Scenario: A content filter
- **WHEN** a response ends `incomplete` with reason `content_filter`
- **THEN** the `result` has `reason` `refused`

#### Scenario: The output limit
- **WHEN** a response ends `incomplete` with reason `max_output_tokens`
- **THEN** the `result` has `reason` `output-limit`

#### Scenario: The turn limit
- **WHEN** a run reaches `maxTurns` while the model is still calling tools
- **THEN** the `result` has `reason` `turn-limit`

#### Scenario: The token budget
- **WHEN** a run spends `maxTotalTokens` after a response that asks for a tool call
- **THEN** the `result` has `reason` `budget`

#### Scenario: Retries run out
- **WHEN** every attempt is answered 500
- **THEN** the `result` has `reason` `server`

### Requirement: An endpoint or service that can't serve the run is a configuration failure
A request redirected, answered 404 without OpenAI's error shape, refused with the error code `model_not_found`, or
answered 2xx with a `Content-Type` that isn't a stream, SHALL end the run with `reason` `configuration`: the runtime's
endpoint or model is what needs changing.

#### Scenario: Nothing at the endpoint's path
- **WHEN** a request is answered 404 without OpenAI's error shape
- **THEN** the `result` has `reason` `configuration`

#### Scenario: A redirect
- **WHEN** a request is answered 301
- **THEN** the `result` has `reason` `configuration`

#### Scenario: A model the service doesn't have
- **WHEN** a request is answered 404 with the error code `model_not_found`
- **THEN** the `result` has `reason` `configuration`

#### Scenario: An answer that isn't a stream
- **WHEN** a request is answered 200 with `Content-Type` `application/json`
- **THEN** the `result` has `reason` `configuration`

### Requirement: Failures without an entry are engine, runner or other
A tool call the service sent without a `call_id`, or a response it finished in a shape the runner can't read, SHALL
end with `reason` `engine`, the runner's own unexpected failure
with `runner`, and any other failure (another client error, a failed response whose code the runner doesn't name, an
unknown or other incomplete status) with `other`.

#### Scenario: A tool call without a call id
- **WHEN** a response holds a tool call with no `call_id`
- **THEN** the `result` has `reason` `engine`

#### Scenario: A response finished in the wrong shape
- **WHEN** a response's final event holds a tool call whose arguments are an object rather than JSON text
- **THEN** the `result` has `reason` `engine`

#### Scenario: The runner fails
- **WHEN** the runner raises an exception it didn't expect during a run
- **THEN** the `result` has `reason` `runner`

#### Scenario: An unknown status
- **WHEN** a response ends with status `paused`
- **THEN** the `result` has `reason` `other`

#### Scenario: A failed response retrying can't fix
- **WHEN** a response ends `failed` with the code `invalid_prompt`
- **THEN** the `result` has `reason` `other`

### Requirement: A response's model, when not the runtime's, is a served_model event
When a response's `model` isn't empty and isn't the runtime's model, the runner SHALL send `served_model` naming it,
the first time that model answers in the run, before the response's `turn`, tool calls or `result`. It SHALL NOT also
send a `log` about it. A response with no `model` reports nothing.

#### Scenario: A compatible host answers with another model
- **WHEN** the runtime's model is `gpt-6-luna` and the service's response says `model` `qwen3.5:4b`
- **THEN** the runner sends `served_model` with `model` `qwen3.5:4b` before that response's `turn`, and no `log`
  naming it

#### Scenario: Two responses from the same other model
- **WHEN** both responses of a two-request run say `model` `qwen3.5:4b` and the runtime asked for `gpt-6-luna`
- **THEN** the run has exactly one `served_model`

#### Scenario: The response names the runtime's model
- **WHEN** every response says `model` `gpt-6-luna` and the runtime asked for `gpt-6-luna`
- **THEN** the run has no `served_model` and no `log` about the model

### Requirement: The runtime's endpoint has a path
The runner SHALL refuse `run/start` with `openai.no-runtime`, where `runtime.endpoint`, when the runtime's endpoint
has no path, before any request is sent: an OpenAI-style service serves its API under one, such as `/v1`. The error
SHALL say so and name an endpoint that would fit, and SHALL NOT repeat an endpoint that holds user info.

#### Scenario: Ollama's own address
- **WHEN** a `run/start`'s runtime endpoint is `http://127.0.0.1:11434`
- **THEN** `run/start` is refused with `openai.no-runtime`, where `runtime.endpoint`, saying the endpoint needs a path
  such as `/v1`, and no request is sent

#### Scenario: A trailing slash alone
- **WHEN** a `run/start`'s runtime endpoint is `https://example.com/`
- **THEN** it is refused the same way

#### Scenario: An endpoint with a path
- **WHEN** a `run/start`'s runtime endpoint is `http://127.0.0.1:11434/v1`
- **THEN** the run's requests go to `http://127.0.0.1:11434/v1/responses`

### Requirement: A run told compact compacts after a context-length refusal and asks again
When the service refuses a request of a run told `compact` with `context_length_exceeded`, the runner SHALL replace
old `function_call_output`s with the SDK's stub, oldest first, until the estimate is at or below a named share of the
last accepted request's input tokens. It SHALL then send a `context` event and the request again, not counted as a
turn.

#### Scenario: A refused request, then success
- **WHEN** a run told `compact` has its third request refused with `context_length_exceeded`
- **THEN** the runner sends a `context` event with `kind` `truncated` and `by` `runner`, then sends the third request
  again with the oldest outputs stubbed, and the run's turn count and token usage are unchanged by the refusal

#### Scenario: What is never removed
- **WHEN** a run told `compact` compacts its conversation
- **THEN** the `instructions`, the first `user` message, every output item of the service's replies (including
  `reasoning` items and `function_call`s) and the latest turn's `function_call_output`s are sent unchanged

#### Scenario: Nothing left to remove
- **WHEN** a run told `compact` is refused with `context_length_exceeded` and its only outputs are the latest turn's
- **THEN** no `context` event is sent, and the run ends with `error` and `reason` `context-length`, saying compaction
  found nothing more to remove

#### Scenario: A run told fail
- **WHEN** a run told `fail` has a request refused with `context_length_exceeded`
- **THEN** the request isn't sent again, and the run ends with `error` and `reason` `context-length`

### Requirement: The runner talks to its service only through the openai package
The runner SHALL send every request through the `openai` package, pinned to one version in the lock file, as a
streamed call to the Responses API, and SHALL use no HTTP client of its own. One module alone SHALL import the
package. The runner SHALL be installed as `troupe-run`'s `openai` extra, not in its base install.

#### Scenario: The one module that imports it
- **WHEN** the import contracts are checked
- **THEN** exactly one module of the runner imports `openai`, and a scratch module elsewhere in the runner that imports
  it fails the check

#### Scenario: The request is unchanged
- **WHEN** a run's first request is sent through the library
- **THEN** the fake endpoint receives a `POST` to the endpoint followed by `/responses` whose JSON body is the same
  object today's runner sends for the same run

#### Scenario: The extra
- **WHEN** `troupe-run`'s dependencies are read
- **THEN** `troupe-runner-openai` is in the `openai` extra and in `all`, and not in the base dependencies

### Requirement: The library's dependencies are licensed and installable everywhere troupe runs
Every package the runner depends on through `openai` SHALL pass the repository's licence check, and SHALL install on
Linux, macOS and Windows for every Python version troupe supports.

#### Scenario: The licence check
- **WHEN** `scripts/check.py` checks the lock file
- **THEN** `openai` and every package it pulls in are on a tier of the licence list, any weak-copyleft one from a
  package index

#### Scenario: Every platform
- **WHEN** CI installs `troupe-run[openai]` on Linux, macOS and Windows for each supported Python
- **THEN** it installs, and the runner answers `initialize`

### Requirement: The library finds nothing of its own
The runner SHALL give the library its base URL, its credential or the absence of one, its HTTP client and every
header itself, so that no environment variable the library would otherwise read (`OPENAI_API_KEY`,
`OPENAI_ADMIN_KEY`, `OPENAI_BASE_URL`, `OPENAI_ORG_ID`, `OPENAI_PROJECT_ID`, `OPENAI_CUSTOM_HEADERS`) changes where a
request goes or what it carries.

#### Scenario: Variables the library reads
- **WHEN** the runner's environment holds `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_ORG_ID`, `OPENAI_PROJECT_ID`
  and `OPENAI_CUSTOM_HEADERS`, and its runtime has no credential and the endpoint of the fake endpoint
- **THEN** every request reaches the fake endpoint with no `Authorization`, `OpenAI-Organization` or
  `OpenAI-Project` header and none of the custom headers, and no request goes to the variable's base URL

#### Scenario: A runtime credential beside the variable
- **WHEN** the runner's environment holds `OPENAI_API_KEY` and its runtime has the credential `sk-canary-0123456789`
- **THEN** every request's `Authorization` header is `Bearer sk-canary-0123456789`

### Requirement: The library's own logging stays out of the run's output
The runner SHALL keep the library's loggers off standard output and pass only their warnings and above to standard
error, masked and cut to fit, whatever `OPENAI_LOG` says. Warnings the library's models raise while serialising a
response in a shape they don't expect SHALL NOT reach standard error.

#### Scenario: Debug logging asked for
- **WHEN** the runner's environment holds `OPENAI_LOG=debug`
- **THEN** standard output holds only protocol messages, and standard error holds no request header

#### Scenario: A wrong-shaped response
- **WHEN** a response's tool call has arguments that are an object
- **THEN** the run ends as the wrong-shape requirement says, and standard error holds no serialiser warning

### Requirement: Every timeout the library applies is one of the runner's named settings
Every timeout the library applies (connect, read, write and pool) SHALL be set from the runner's named settings, never
left to the library's default, and the runner's README SHALL name each setting and its default.

#### Scenario: A held connection
- **WHEN** the fake endpoint accepts a request and sends nothing
- **THEN** the runner abandons it after its named stream timeout, not the library's ten-minute default, and retries
  it as `network`

### Requirement: The transcript is what the library exposes
The runner SHALL send as transcript records, in order and before the events they lead to: each request's parameters
as passed to the library (`sent`); each stream event as the library parsed it, serialised, and each error body or
2xx body that isn't a stream (`received`); and each response's status with the headers named in one place, and each
stream it abandons (`note`).

#### Scenario: A run's transcript
- **WHEN** a run makes one request and gets one streamed response
- **THEN** its transcript holds a `sent` record of the request's parameters, then a `note` of the response's status,
  then one `received` record for each event of the stream, in order

#### Scenario: No request header
- **WHEN** any transcript record is read
- **THEN** none holds a request header

#### Scenario: An error response
- **WHEN** a request is answered 429 with a JSON body
- **THEN** the transcript holds a `note` naming status 429 and the kept headers, then a `received` record holding
  that body

#### Scenario: A successful answer that isn't a stream
- **WHEN** a request is answered 200 with `Content-Type: application/json`
- **THEN** the transcript holds a `received` record that is that response's body

#### Scenario: A broken stream
- **WHEN** a response's stream breaks off and the runner abandons it
- **THEN** the transcript holds a `note` saying why, after the stream's last `received` event

### Requirement: A stream's lines are capped below the library
The runner SHALL refuse to read a line of a response's body longer than its named line limit, counting bytes as they
arrive, beneath the library, so an over-long stream is never read whole into memory. It SHALL ask for no content
encoding, and refuse a successful response sent encoded before reading its body. Either SHALL be dropped and retried
as a network failure, naming the limit. An error sent encoded SHALL end the run for its status.

#### Scenario: A line past the limit
- **WHEN** a response's stream sends a line longer than the runner's line limit
- **THEN** a `retry` with reason `network` follows, its message names the limit, and the runner never holds more than
  the limit and one read of that line

#### Scenario: A compressed response
- **WHEN** a response is sent with `Content-Encoding: gzip`, its one line past the limit once decoded
- **THEN** none of its body is read, and a `retry` with reason `network` follows, naming the encoding and the limit

#### Scenario: An error sent compressed
- **WHEN** a request is answered 401 with `Content-Encoding: gzip` and OpenAI's error shape
- **THEN** no `retry` is sent, and the run ends with an `error` result with `reason` `authentication`, holding the
  service's message

### Requirement: Each request carries only the headers it needs
Each request the runner sends SHALL carry only the headers the request needs, named in one place in the runner, with
the runner's own `User-Agent`. No header the library or its HTTP client adds for its own reasons, such as the
library's telemetry naming the operating system, CPU architecture, Python version or package version, SHALL leave the
runner.

#### Scenario: The headers a request carries
- **WHEN** the fake endpoint receives a run's request
- **THEN** its headers are only those the runner names, its `User-Agent` is the runner's, and none starts `X-`

### Requirement: Only the runner retries
The library's own retries SHALL be off, so the only retries a request gets are the runner's, within its named
maximum attempts, each reported as a `retry` event.

#### Scenario: Only the runner retries
- **WHEN** every request is answered 500 and the runner's maximum attempts is 5
- **THEN** the fake endpoint receives exactly 5 requests, and the runner sends 4 `retry` events

### Requirement: A body read whole stops at a named limit
A body the runner reads whole, an error's or a successful answer's that isn't a stream, SHALL be read no further than
the runner's named body limit, beneath the library, however its lines are split, and the run SHALL end as that status
or answer says.

#### Scenario: An error that never ends
- **WHEN** a request is answered 401 with a body of short lines that never ends
- **THEN** the runner reads no further than its body limit, sends no `retry`, and the run ends with an `error` result
  with `reason` `authentication`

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
