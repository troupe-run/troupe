# anthropic-runner-failures Specification

## Purpose

Capability: `cap:actor-runners`

How the Anthropic runner handles a request that fails: transient failures and a broken stream are retried by the runner
within named limits, and every other failure, a context-length refusal included, ends the run with its reason.

## Requirements

### Requirement: Transient failures are retried by the runner, not the library
The library's own retries SHALL be off. A request failing with a rate limit (429), a server error (500 or above,
`overloaded_error` included, in a status or in a stream's `error` event), a network error or a timeout SHALL be
retried up to the runner's named attempts, with a growing delay, each retry first reported as a `retry` event.

#### Scenario: Overloaded, then success
- **WHEN** the first request is answered 529 with `overloaded_error` and the second succeeds
- **THEN** a `retry` event with attempt 1 and reason `server` comes before the second request, and the run goes on

#### Scenario: Retries run out
- **WHEN** every attempt is answered 500 and the runner makes at most 3 attempts, the first included
- **THEN** the service receives exactly 3 requests, the runner sends 2 `retry` events, and the run ends with `error`
  and `reason` `server`, naming the status and the attempts made

#### Scenario: An error event mid-stream
- **WHEN** a reply's stream sends an `error` event with type `overloaded_error`
- **THEN** the reply is dropped, and a `retry` with reason `server` follows

### Requirement: A rate limit's Retry-After is honoured within a named cap
When a 429 or a server error carries `retry-after-ms` or `Retry-After`, the retry's delay SHALL be that value. A 429
asking a longer wait than the runner's named maximum delay SHALL end the run with `error`, `reason` `rate-limit`,
naming the wait asked for, and a server error's delay SHALL be cut to that maximum.

#### Scenario: A short wait
- **WHEN** a request is answered 429 with `Retry-After: 2`
- **THEN** the `retry` event has reason `rate-limit` and `delayMs` 2000

#### Scenario: A wait longer than the cap
- **WHEN** a request is answered 429 with `Retry-After` an hour
- **THEN** the run ends with an `error` result with `reason` `rate-limit`, naming the hour asked for and the cap

### Requirement: Failures retrying can't fix end the run at once
A failure that isn't transient SHALL NOT be retried, and SHALL end the run with an `error` result naming the status,
the error's type and the service's message, with the reason the runner's one table gives it: `authentication_error`
and `permission_error` `authentication`, `billing_error` `quota`, and a client error the table doesn't name `other`.

#### Scenario: A rejected credential
- **WHEN** the first request is answered 401 with `authentication_error`
- **THEN** no request is retried, and the run ends with `error` and `reason` `authentication`, holding the service's
  message

#### Scenario: Out of credit
- **WHEN** a request is answered 402 with `billing_error`
- **THEN** it isn't retried, and the run ends with `error` and `reason` `quota`

### Requirement: An endpoint or service that can't serve the run is a configuration failure
A request redirected, answered 404 (a model the service doesn't have, or nothing at the endpoint's path), or answered
2xx with a `Content-Type` present that isn't `text/event-stream`, SHALL end the run with `reason` `configuration`, not
retried. A 404 without the API's error shape SHALL name the URL and say the endpoint must be the API's base URL.

#### Scenario: Nothing at the endpoint's path
- **WHEN** a request is answered 404 without the Messages API's error shape
- **THEN** the run ends with `error` and `reason` `configuration`, naming the URL it was sent to

#### Scenario: A model the service doesn't have
- **WHEN** a request is answered 404 with `not_found_error` about the model
- **THEN** the run ends with `error` and `reason` `configuration`

#### Scenario: An answer that isn't a stream
- **WHEN** a request is answered 200 with `Content-Type: application/json`
- **THEN** the run ends with `error` and `reason` `configuration`, saying the runner asked for a stream

### Requirement: A broken stream is retried as a network failure
A reply's stream cut short SHALL be dropped whole, including any tool calls it had begun, and the request retried as a
network failure. A stream is cut short when it ends before `message_stop`, breaks, or sends nothing for the runner's
named stream timeout.

#### Scenario: The connection drops mid-reply
- **WHEN** a reply's stream stops halfway through a `tool_use` block's input
- **THEN** no `tool_call` event is sent for it, a `retry` with reason `network` follows, and the retried reply is used

#### Scenario: The stream goes quiet
- **WHEN** a reply's stream sends nothing for longer than the stream timeout
- **THEN** the request is abandoned and retried, with a `retry` event with reason `network`

### Requirement: A reply the runner can't read ends the run
A reply the service finished but the library or the runner can't read (an event that isn't JSON, a delta for a
content block it never started, a `tool_use` without an id or a name) SHALL end the run at once with `error` and
`reason` `engine`, naming what was wrong, not retried, and no tool call from it SHALL be carried out.

#### Scenario: An event that isn't JSON
- **WHEN** a reply's stream holds the line `data: not json` followed by a blank line
- **THEN** no `retry` event is sent, and the run ends with `error` and `reason` `engine`, saying an event in the reply
  isn't JSON

### Requirement: The runner's unexpected failure is a runner failure
An exception the runner didn't expect during a run SHALL end it with `error` and `reason` `runner`, and any failure
the runner's tables don't name with `other`, its message naming what happened.

#### Scenario: The runner fails
- **WHEN** the runner raises an exception it didn't expect during a run
- **THEN** the `result` has `reason` `runner`

### Requirement: A context-length refusal ends the run with context-length
A failure the runner's one table of context-length signals names SHALL NOT be retried, and SHALL end a run told
`fail` with `error` and `reason` `context-length`, saying the conversation is longer than the model's context. The
table SHALL hold Claude's `prompt is too long` refusal and each local engine's own signal the runner is proved against.

#### Scenario: Claude's refusal
- **WHEN** a request is answered 400 with `invalid_request_error` and the message `prompt is too long: 210000 tokens >
  200000 maximum`
- **THEN** it isn't retried, and the run ends with `error` and `reason` `context-length`

#### Scenario: LM Studio's refusal
- **WHEN** a reply's stream holds an `error` event with `api_error` and the message `The number of tokens to keep from
  the initial prompt is greater than the context length`
- **THEN** it isn't retried as a server error, and the run ends with `error` and `reason` `context-length`
