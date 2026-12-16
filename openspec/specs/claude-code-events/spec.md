# claude-code-events Specification

## Purpose

Capability: `cap:actor-runners`

How the Claude Code runner maps Claude Code's stream-json records onto run events: init, turns, tool calls and their
results, retries, rate limits, served models, the context limit and compaction, errors, and the one result.

## Requirements

### Requirement: System init maps to the init event
A `system` record with subtype `init` SHALL map to the `init` event: runner `claude-code` and its version, the
record's `tools`, and engine name `claude-code` with the record's `claude_code_version` and `model`.

#### Scenario: Init from a fixture
- **WHEN** the `success-with-tools` fixture's init line is mapped
- **THEN** the event is `init` with engine version `2.1.296`, model `claude-haiku-5-5` and the record's 22 tools

### Requirement: The runner sends init before any other event
`init` SHALL be the first event. A `log` about a record before the init record SHALL be held and sent after `init`.
If any other event comes before the init record, or Claude Code ends without one, the runner SHALL first send an
`init` with no `engine` and no tools.

#### Scenario: A record before the init record
- **WHEN** Claude Code writes a `system` record of subtype `ui_invalidate`, then its init record
- **THEN** the first event is the `init` mapped from the init record, followed by the `debug` log noting
  `ui_invalidate`

#### Scenario: Claude Code exits before its init
- **WHEN** Claude Code writes nothing to standard output and exits 1
- **THEN** the runner sends `init` with no `engine`, a `log` error naming the exit code, and no `result`

### Requirement: Assistant messages map to turns and tool calls
An `assistant` record SHALL map to a `turn` with role `assistant` for its text blocks joined, when it has any text,
then one `tool_call` per `tool_use` block with its id, its tool name and its input as compact JSON. An API failure,
an `assistant` record with `error` set, maps the same way.

#### Scenario: A tool call
- **WHEN** an assistant record holds one `tool_use` block for `Write` with id `toolu_1`
- **THEN** the event is `tool_call` with `callId` `toolu_1`, `tool` `Write` and `inputSummary` the input as compact
  JSON

#### Scenario: An API failure
- **WHEN** an assistant record has `error` `authentication_failed` and the text `Invalid API key`
- **THEN** the event is a `turn` with role `assistant` and text `Invalid API key`

### Requirement: Tool results map to tool_result events
A `user` record's `tool_result` blocks SHALL each map to a `tool_result` with the block's `tool_use_id`, `isError`
from its `is_error` (false when absent), its text as `outputSummary`, and its text's UTF-8 length as `outputBytes`.
A block whose id matches no earlier `tool_call` SHALL map to a `log` warning instead.

#### Scenario: A tool result
- **WHEN** a user record holds a `tool_result` for `toolu_1` with content `1\thi`
- **THEN** the event is `tool_result` with `callId` `toolu_1`, `isError` false, `outputSummary` `1\thi` and
  `outputBytes` 4

#### Scenario: A result for an unknown call
- **WHEN** a `tool_result` names an id no `tool_call` had
- **THEN** the runner sends a `log` warning naming the id, and no `tool_result`

### Requirement: API retries map to retry events
A `system` record with subtype `api_retry` SHALL map to `retry` with its attempt, `max_retries` as `maxAttempts`, and
`retry_delay_ms` as `delayMs`. Its reason SHALL be `authentication` for error `authentication_failed`, `rate-limit`
for status 429, `server` for 5xx, `network` for no status, and `other` otherwise.

#### Scenario: An authentication retry
- **WHEN** an `api_retry` record has error `authentication_failed` and status 401
- **THEN** the event is `retry` with reason `authentication` and message `authentication_failed (HTTP 401)`

#### Scenario: A refused connection
- **WHEN** an `api_retry` record has error `unknown` and status null
- **THEN** the event is `retry` with reason `network` and message `unknown (no HTTP response)`

### Requirement: Rate limit records are reported only when not allowed
A `rate_limit_event` record SHALL map to no event while its status is `allowed`, and otherwise to a `log` warning
naming the status and the limit's type.

#### Scenario: Allowed
- **WHEN** a `rate_limit_event` has status `allowed`
- **THEN** no event is sent, and the line is still in the transcript

#### Scenario: Rejected
- **WHEN** a `rate_limit_event` has status `rejected` and type `five_hour`
- **THEN** the event is a `log` warning naming `rejected` and `five_hour`

### Requirement: The result record maps to the result event
A `result` record SHALL map to `result` with status `error` when `is_error` is true or its subtype isn't `success`,
and `ok` otherwise. It SHALL carry the record's text (or its subtype when it has none), turns, duration, the four
usage counters it has, and cost.

#### Scenario: An error under a success subtype
- **WHEN** a result record has subtype `success`, `is_error` true and result `Invalid API key`
- **THEN** the event is `result` with status `error` and message `Invalid API key`

#### Scenario: Usage counters
- **WHEN** a result record's usage has `input_tokens` 6, `output_tokens` 253, `cache_read_input_tokens` 42158 and
  `cache_creation_input_tokens` 5737
- **THEN** the result's usage is `inputTokens` 6, `outputTokens` 253, `cacheReadTokens` 42158 and
  `cacheWriteTokens` 5737

#### Scenario: A budget stop
- **WHEN** a result record has subtype `error_max_budget_usd` and no result text
- **THEN** the event is `result` with status `error`, message `error_max_budget_usd` and `reason` `budget`

### Requirement: Permission denials are reported before the result
When a `result` record lists permission denials, the runner SHALL send a `log` warning naming each denied tool before
the `result` event.

#### Scenario: A denied write
- **WHEN** a result record's `permission_denials` names `Write` once
- **THEN** a `log` warning naming `Write` comes immediately before the `result`

### Requirement: Records the mapping doesn't name are kept and noted
A record type, or system subtype, the mapping doesn't name SHALL map to no event except a `debug` log the first time
that type appears in the run. A line that isn't a JSON object SHALL map to a `warning` log. Neither SHALL end the run.

#### Scenario: A new record type
- **WHEN** Claude Code writes two records of a type `widget` the mapping doesn't know
- **THEN** the runner sends one `debug` log naming `widget`, and both lines are in the transcript

#### Scenario: A line that isn't JSON
- **WHEN** Claude Code writes the line `Update available`
- **THEN** the runner sends a `log` warning saying a line wasn't JSON, and the line is in the transcript

### Requirement: The runner never invents a result
The runner SHALL send a `result` only for a `result` record Claude Code wrote. When Claude Code ends without one, the
runner SHALL send no `result`. A `result` record it can't read SHALL map to a `log` error and no `result`.

#### Scenario: Terminated without a result
- **WHEN** the `terminated-no-result` fixture plays and Claude Code exits 143
- **THEN** the runner sends no `result`, and the host derives the outcome the fixture states

### Requirement: Summaries fit below the event limit
Each `turn` text, `inputSummary` and `outputSummary` SHALL be cut, on a UTF-8 boundary, so that the event serialises
within `limits.eventMaxBytes` and the runner's own summary limit. A cut summary SHALL end by saying how many bytes were
left out.

#### Scenario: A long tool output
- **WHEN** a tool result's text is 1 MiB and `eventMaxBytes` is 65536
- **THEN** the `tool_result` event serialises within 65536 bytes, its `outputBytes` is 1048576, and its summary ends
  by naming the bytes left out

### Requirement: An error result's reason comes from Claude Code's own fields
An `error` result's reason SHALL come from one table in the runner, never from the record's text. A subtype other than
`success` SHALL map by subtype: `error_max_turns` to `turn-limit`, `error_max_budget_usd` to `budget`,
`error_during_execution` to `engine`, any other to `other`. An API error SHALL map by its error code, then its HTTP
status.

#### Scenario: The turn limit
- **WHEN** a result record has subtype `error_max_turns`
- **THEN** the event is `result` with status `error` and `reason` `turn-limit`

#### Scenario: An error during execution
- **WHEN** a result record has subtype `error_during_execution`
- **THEN** the `result` has `reason` `engine`

#### Scenario: A subtype the table doesn't name
- **WHEN** a result record has subtype `error_widget`
- **THEN** the `result` has status `error` and `reason` `other`

### Requirement: An API error maps by its error code, then the last retry, then its status
For an `is_error` result record under subtype `success` that isn't a context limit, the reason SHALL be, in order: the
last assistant record's `error` code (`authentication_failed` to `authentication`, `billing_error` to `quota`,
`rate_limit` to `rate-limit`, `max_output_tokens` to `output-limit`); else the last `retry` since an assistant record
without an error; else, for `terminal_reason` `api_error`, its `api_error_status` as a retry maps it; else `other`.

#### Scenario: A rejected key
- **WHEN** the `is-error-success-subtype` fixture plays: its last assistant record has error `authentication_failed`
  and its result record `api_error_status` 401
- **THEN** the `result` has status `error` and `reason` `authentication`

#### Scenario: Rate limited until the retries ran out
- **WHEN** the `rate-limit-retries` fixture plays
- **THEN** the `result` has `reason` `rate-limit`

#### Scenario: Overloaded until the retries ran out
- **WHEN** the `server-retries` fixture plays
- **THEN** the `result` has `reason` `server`

#### Scenario: A refused connection Claude Code calls a server error
- **WHEN** the `network-retries` fixture plays: its retries have reason `network`, its last assistant record has error
  `server_error`, and its result record `api_error_status` null
- **THEN** the `result` has `reason` `network`

#### Scenario: An error code the table doesn't name, and no retry
- **WHEN** a run sent no retry, and its result record has `is_error` true, `terminal_reason` `api_error` and
  `api_error_status` 503, after an assistant record whose error is `widget_error`
- **THEN** the `result` has `reason` `server`

#### Scenario: An error with nothing to go on
- **WHEN** a result record has `is_error` true under subtype `success`, no retry came before it, no assistant record
  has an error, and its `terminal_reason` isn't `api_error`
- **THEN** the `result` has `reason` `other`

#### Scenario: An API error that recovered
- **WHEN** a run retries a rate limit, gets an assistant record with error `rate_limit`, then an assistant record
  without an error, and ends with a result record with `is_error` true and `terminal_reason` `completed`
- **THEN** the `result` has `reason` `other`

### Requirement: An assistant message's other model is a served_model event
When an `assistant` record's `message.model` isn't empty, isn't `<synthetic>` (Claude Code's mark on a message it made
itself) and isn't the model `system/init` named, the runner SHALL send `served_model` naming it, the first time that
model appears in the run, before the record's `turn` and tool calls. A subagent's messages count the same.

#### Scenario: A fallback model answers
- **WHEN** `system/init` names `claude-opus-5-5` and an assistant record's `message.model` is `claude-sonnet-5-5`
- **THEN** the runner sends `served_model` with `model` `claude-sonnet-5-5`, then that record's `turn` and tool calls

#### Scenario: A message Claude Code made itself
- **WHEN** an assistant record's `message.model` is `<synthetic>`
- **THEN** no `served_model` is sent for it

#### Scenario: Init's own model
- **WHEN** every assistant record's `message.model` is the model `system/init` named
- **THEN** the run has no `served_model`

### Requirement: The result's other models are served_model events before it
For each model named in the `result` record's `modelUsage` that isn't `<synthetic>`, isn't `system/init`'s model and
hasn't been reported, the runner SHALL send `served_model`, in the order `modelUsage` lists them, before the
permission-denial `log` warnings and the `result`.

#### Scenario: A model only the result names
- **WHEN** `system/init` names `claude-opus-5-5`, every assistant record is from it, and the result's `modelUsage` has
  `claude-opus-5-5` and `claude-haiku-5-5`
- **THEN** the runner sends `served_model` with `model` `claude-haiku-5-5`, then the `result`

#### Scenario: A model already reported
- **WHEN** an assistant record already led to `served_model` for `claude-sonnet-5-5`, and the result's `modelUsage`
  names it too
- **THEN** no second `served_model` is sent for it

### Requirement: Claude Code's context limit maps to context-length
An `is_error` result record under subtype `success` whose `terminal_reason` is `prompt_too_long` (the API refused the
request as too long) or
`blocking_limit` (Claude Code stopped before sending a request that would not fit) SHALL map to a `result` with status
`error` and `reason` `context-length`, whatever error code or retry came before it. A failed subtype still maps by its
subtype.

#### Scenario: The API refuses a request as too long
- **WHEN** the `context-limit-refused` fixture plays: its last assistant record has error `invalid_request` and its
  result record `terminal_reason` `prompt_too_long` and `api_error_status` 400
- **THEN** the `result` has status `error` and `reason` `context-length`

#### Scenario: Claude Code stops before the request
- **WHEN** the `context-limit-blocked` fixture plays: its result record has `terminal_reason` `blocking_limit` and no
  `api_error_status`
- **THEN** the `result` has status `error` and `reason` `context-length`

#### Scenario: A context limit after a rate limit retry
- **WHEN** a run retries a rate limit, and then ends with a result record with `is_error` true and `terminal_reason`
  `prompt_too_long`
- **THEN** the `result` has `reason` `context-length`

#### Scenario: A failed subtype that names the context limit
- **WHEN** a result record has subtype `error_during_execution`, `is_error` true and `terminal_reason`
  `prompt_too_long`
- **THEN** the `result` has `reason` `engine`

### Requirement: Claude Code's compaction is a context event
A `system` record with subtype `compact_boundary` SHALL map to a `context` event with `kind` `compacted` and `by`
`engine`, carrying `tokensBefore` from its `compact_metadata.pre_tokens` and `tokensAfter` from `post_tokens`, each
when it is a whole number of zero or more.
`system` records with status `compacting` or a `compact_result` SHALL map to debug `log` events, not `context` events.

#### Scenario: A compaction that succeeds
- **WHEN** the `compaction-proactive` fixture plays
- **THEN** the runner sends one `context` event with `kind` `compacted`, `by` `engine`, and `tokensBefore` and
  `tokensAfter` from the boundary record, before the events of the turn that follows it, and the run ends `ok`

#### Scenario: A compaction after a refusal
- **WHEN** the `compaction-reactive` fixture plays: the API refuses a request as too long, and Claude Code compacts
- **THEN** the runner sends one `context` event with `kind` `compacted` and `by` `engine`, and the run ends `ok`

#### Scenario: A compaction that fails
- **WHEN** a run's records show status `compacting`, then a `compact_result` of `failed`, then a result record with
  `terminal_reason` `blocking_limit`
- **THEN** no `context` event is sent, and the run ends with `error` and `reason` `context-length`

#### Scenario: A compaction the run didn't ask for
- **WHEN** a run told `fail` receives a `compact_boundary` record
- **THEN** the runner still sends a `context` event for it
