# troupe-runner-openai

An actor runner for troupe that drives OpenAI's [Responses API](https://developers.openai.com/api/docs/guides/streaming-responses),
or any service that serves it (local Ollama does, under `/v1`), with troupe's own tool loop (#162). The model asks for
tool calls; the runner carries each one out with the [plugin SDK](../../packages/troupe-plugin-sdk/README.md)'s seven
file tools, checked against the actor's declared effects, and sends the result back. No Claude Code is involved.

It speaks the [runner contract](../../contributing/runners.md) over standard input and output, imports nothing of
troupe's but the SDK, and talks to the service through the [`openai`](https://pypi.org/project/openai/) package,
pinned, from one module, `service.py`. With a library, it comes as an extra: install `troupe-run[openai]`
([Install](../../docs/opening-night/install.md#runners-that-come-as-extras)). An actor on it without the extra is
refused, naming the extra.

The runner decides for the library what the library would otherwise decide for itself: its own retries are off, it
follows no redirect, its timeouts are the runner's [named settings](#limits), it reads proxies and certificates as the
standard library does, and it finds no key, base URL, organisation, project or header of its own (the runner removes
every `OPENAI_*` variable from its environment, `OPENAI_LOG` included). The library's warnings go to standard error,
masked; nothing it logs reaches standard output.

[Try it on OpenAI](https://github.com/troupe-run/troupe/blob/main/docs/opening-night/first-performance.md#try-it-on-openai)
runs an actor on it in a new theatre. To add one to a theatre you have, then commit `.troupe` and perform it:

```sh
troupe config set actors.writer.runner=openai actors.writer.runtime=openai actors.writer.model=gpt-6-luna actors.writer.options.maxTurns=5 actors.writer.options.maxTotalTokens=20000 'actors.writer.effects.write=["**"]' 'actors.writer.expect=[]'
```

Start with low limits, as here, and raise them once the actor behaves: a run on a hosted model costs money. It needs
your key in `OPENAI_API_KEY`.

## Options

Both are optional. Any option the runner doesn't define is refused (`openai.unknown-option`), and a value of the wrong
shape too (`openai.invalid-options`), naming the option. The endpoint, the model and the key come from the actor's
runtime, never from its options.

| Option | Shape | Default | What it does |
|---|---|---|---|
| `maxTurns` | a whole number, 1 or more | 50 | The requests one run may make, counted across a pause. Reaching it ends the run with an `error` result |
| `maxTotalTokens` | a whole number, 1 or more | 1,000,000 | Input plus output tokens over the run, as the service reports them, checked after each response and counted across a pause. Spending it ends the run with an `error` result |

With no price from the service, the token budget is what bounds a run's spend. Every request carries the whole
conversation, so a long run's input grows with the square of its turns.

## The runtime and its credential

An actor on this runner names a [runtime](../../docs/stagecraft/runtimes.md): troupe's built-in `openai`
(`https://api.openai.com/v1`, its key in `OPENAI_API_KEY`), or one of your own whose endpoint has a path, such as
`/v1`: requests go to `<endpoint>/responses`. An endpoint with no path is refused, since a server's root usually serves
another API: config refuses an actor on it, naming the runtimes that fit, and `troupe perform` refuses one that a
`TROUPE_RUNTIME_<NAME>_ENDPOINT` leaves without a path (`runtime.unfit`). The runner refuses it too
(`openai.no-runtime`). troupe resolves its endpoint and model
and hands them over in `run/start`, and puts the key, when the runtime has one, in the runner's environment as
`TROUPE_RUNTIME_CREDENTIAL`, under no other name.

- The key goes only in each request's `Authorization: Bearer` header, to the runtime's endpoint.
- A key holding a character a request header can't carry (anything but visible ASCII), such as a line ending from a
  `.env` file or a letter outside ASCII, is refused by troupe
  before the runner starts (`runtime.credential-malformed`). The runner checks again
  (`openai.malformed-credential`), since a runner can't assume its host did.
- A runtime with a key and a plain `http` endpoint to another machine is refused (`openai.insecure-endpoint`). Plain
  `http` is for a server on this machine.
- A redirect is never followed, so neither the key nor the conversation goes anywhere the runtime didn't name.
- Each request carries only the headers it needs, with the runner's own `User-Agent`: the library's telemetry
  headers (`X-Stainless-*`, naming the OS, CPU, Python and package versions) are removed before it leaves.
- Everything the runner sends troupe, and its standard error, has the key masked as `[credential]`, and a masked echo
  of it too, such as OpenAI's `sk-proj-****...abcd` in a 401.

The built-in `ollama` runtime points at Ollama's own API, not its `/v1`, and config refuses it for this runner. To run
this runner on Ollama, define a runtime of your own at its `/v1`, and point the actor at it with a model Ollama has:

```sh
troupe config set runtimes.ollama-v1.endpoint=http://127.0.0.1:11434/v1
troupe config set actors.writer.runtime=ollama-v1 actors.writer.model=qwen3.5:4b
```

## What it sends the service

Each request is `POST <endpoint>/responses`, streamed, with:

- `instructions`: the runner's fixed instructions, then the actor's character;
- `input`: the direction as the first user message, then, after each response that called tools, its output items
  unchanged (reasoning included) and one `function_call_output` per call;
- `tools`: the SDK's seven tools, as `function` tools with `strict` false (the API makes a tool strict unless told,
  and the SDK's optional fields don't fit strict mode);
- `store: false` and no previous response id, so the service keeps nothing of the run;
- `include: ["reasoning.encrypted_content"]`, so a reasoning model's reasoning can be sent back.

## Run events

| From the service | Run event |
|---|---|
| the runtime's model | `init`, with engine `responses` and the model; `effects` is `checked` |
| a response's output text | a `turn` |
| a response's reasoning | none; the transcript keeps it |
| each `function_call` output item | `tool_call` and `tool_result`, from the SDK |
| a request made again (see [Retries](#retries)) | `retry` |
| a response's `model`, when it isn't the runtime's | `served_model`, the first time that model answers, before the response's other events; a name that isn't a model's shape is a `log` warning instead |
| a response with no usage | a `log` warning, once; the result then has no usage |
| a completed response with no function call | `result` `ok`, with its text |
| anything in [How a run ends](#how-a-run-ends) | `result` `error`, saying why |

`result.usage` sums each response's usage: `cacheReadTokens` is `input_tokens_details.cached_tokens` and
`cacheWriteTokens` is `cache_write_tokens`, each when every response reports it, and `inputTokens` is the input less
whichever of them the result carries. A cache counter the service didn't report is left out, never given as 0.
`costUsd` is set only when the service reports a cost; OpenAI reports none. When no cost is reported and the theatre
prices the run's model, the result carries `estimatedCostUsd` instead: the usage at that price, marked as an estimate.
Price a model with every rate its runs use, cache reads and writes included (OpenAI runs nearly always use the prompt
cache, and a run that used a kind of token the price has no rate for gets no estimate):

```sh
troupe config set 'runtimes.openai.prices.gpt-5-mini={"input": 0.25, "cacheRead": 0.025, "cacheWrite": 0, "output": 2}'
```

[Price a model](../../docs/stagecraft/runtimes.md#price-a-model-for-an-estimated-cost) says more. The runner never
estimates from a price of its own.

## Retries

A request is made again, up to 5 attempts, after a growing delay (1 s, doubled each time, at most 60 s), each reported
first as a `retry` event:

| What happened | `retry` reason |
|---|---|
| 429, unless its code is `insufficient_quota`. The delay is `Retry-After` when it gives one; a longer wait than 60 s ends the run instead | `rate-limit` |
| 500 or above | `server` |
| a failed response or an `error` event whose code is the service's own failure (`server_error`) | `server` |
| no connection, a timeout, or a stream cut short: silent for 120 s, broken, ended before its final event arrived with its blank line, a line longer than 16 MiB, a successful response sent compressed (the runner asks for none, since it counts each line's bytes as they arrive; an error sent compressed is read, bounded, and ends the run for its status), or bytes that aren't UTF-8 | `network` |

## Pausing mid-step

The runner accepts the contract's `resume` capability. When `run/start` offers pausing tools (`pausing`, for an actor
whose `tools` lists any of `wait`, `wait-until`, `ask` and `wait-for`), it offers each to the model after the file tools, and `init`'s `tools`
names them too. A call is checked against the tool's declared inputs, so `{"for": "soon"}` is an error result the model
can correct, and nothing pauses.

A valid call pauses the run once the reply's other calls have run. A second pausing call in the same reply isn't run:
its result is an error saying only one is taken per turn. The runner then writes its conversation to `pausing`'s path
(every `input` item as it would send it next, the requests made, the tokens spent, the turn, and the tool outputs
compaction may stub), and sends a `paused` result naming the call, with this part's turns and usage and no outputs. It
makes no further request.

Started again with `resume`, it reads that conversation, refusing `run/start` with `runner.invalid-params` if it isn't
one it wrote, before anything is sent. It sends `init` and the paused call's `tool_result`, from `resume.seq`, then
makes its next request: every earlier item unchanged, then a `function_call_output` item for the call holding its
result. `maxTurns` counts requests, and `maxTotalTokens` tokens, across both parts. See the
[runner guide](../../contributing/runners.md) for the contract's side.

## How a run ends

Besides a completed reply, each of these ends the run with an `error` result naming it and giving its `reason`, and
nothing is retried:

| What happened | Its message says | `reason` |
|---|---|---|
| 401 or 403 | the service refused the credential, with its message | `authentication` |
| 429 `insufficient_quota` | the account is out of quota | `quota` |
| 429 asking to wait longer than the runner waits | the wait asked for, and the cap | `rate-limit` |
| 400 `context_length_exceeded`, in a run told `fail`, or told `compact` with nothing left to remove | the conversation is longer than the model's context, and, when told `compact`, that compaction found nothing more to remove | `context-length` |
| 404 without OpenAI's error shape | the URL it tried, and that the endpoint must be the API's base, often ending in `/v1` | `configuration` |
| 404 `model_not_found` | the service has no such model | `configuration` |
| a 3xx | the status and where it pointed; never followed | `configuration` |
| any other 4xx | the status and the service's message | `other` |
| a failed response, or an `error` event, with any other code | the code and the service's message | `other` |
| `incomplete`, reason `max_output_tokens` | the output limit | `output-limit` |
| `incomplete`, reason `content_filter` | the content filter | `refused` |
| `incomplete` for another reason | the reason | `other` |
| a refusal in an output message | the model refused, with its words | `refused` |
| a function call with no `call_id` | it can't be answered | `engine` |
| a status the runner doesn't know | the status | `other` |
| a response the service finished in a shape it can't read: an event (ended by its blank line) that isn't JSON or has no type, or a final event with a field of the wrong type, such as a tool call's arguments as an object | what was wrong, and that retrying can't fix it; the response's usage is counted when it can be read | `engine` |
| a 2xx whose `Content-Type` is set and isn't `text/event-stream`, such as a plain JSON body | the status, the type, and the service's message or the start of the body | `configuration` |
| `maxTurns` reached | the limit, and the option to raise | `turn-limit` |
| `maxTotalTokens` spent | the budget and the tokens used, and the option to raise | `budget` |
| retries run out | the last failure, and the attempts made | the last retry's |
| the runner fails itself | the error | `runner` |

### Compaction

When `run/start`'s `onContextFull` is `compact` (the actor opted in, or the `compaction` policy is `all`), a 400
`context_length_exceeded` doesn't end the run at once. The runner doesn't know the model's window, so it compacts
only after the service refuses: it replaces the oldest `function_call_output`s with the plugin SDK's stub, saying what
was removed and to call the tool again if it's still needed, down to half the size of the last request the service
accepted. It sends a `context` event (kind `truncated`, by `runner`, the input's item count before and after), then
sends the request again, as the same turn. The refused request used no tokens.

It never changes the instructions (the character), the first input (the direction), any item of the service's
replies (`reasoning` items, `function_call`s and messages, sent back unchanged), or the latest turn's outputs. When
only those are left, the run ends with `context-length`. Encrypted reasoning items can't be shortened, so a run whose
reasoning alone fills the window still fails. [`context-compacted`](fixtures/responses/context-compacted/expected.json)
and [`context-compaction-exhausted`](fixtures/responses/context-compaction-exhausted/expected.json) show both.

## The transcript

The runner conducts an HTTP exchange through the library, so it accepts the contract's `transcript-kinds` capability
and gives each record a kind ([contributing/runners.md](../../contributing/runners.md#record-kinds)). The transcript
holds what the library exposes, not the bytes on the wire. In order:

| Record | Kind | What it holds |
|---|---|---|
| each request's parameters | `sent` | the parameters given to the library, compact JSON: the body it sends, but for key order and spacing |
| each response's status | `note` | `{"status", "headers"}`, compact JSON, with only the headers in `TRANSCRIPT_HEADERS` and `TRANSCRIPT_HEADER_PREFIXES` |
| each event of a response's stream | `received` | the event as the library parsed it, compact JSON, with every field the service sent |
| the body of an error, or of a 2xx that isn't a stream | `received` | the body's bytes, as base64 when they aren't UTF-8 |
| a stream cut short that it abandons | `note` | `{"dropped": "<why>"}` |

Compared with the wire, it leaves out the stream's framing (`event:` lines, blank lines and comments) and an event
the body ended before its blank line, which the library never dispatches. No request header is ever recorded, the
library's own (`User-Agent`, `X-Stainless-*`) included, and neither is the request's URL: the run's start records the
runtime's endpoint, and the URL is that plus `/responses`. Offered no capability (a troupe from before it), the runner sends
the same records without a kind.

## Limits

Every setting is in [`defaults.py`](src/troupe_runner_openai/defaults.py):

| Setting | Default | What it limits |
|---|---|---|
| `DEFAULT_MAX_TURNS` | 50 | Requests in a run, when the options don't set `maxTurns` |
| `DEFAULT_MAX_TOTAL_TOKENS` | 1,000,000 | Tokens in a run, when the options don't set `maxTotalTokens` |
| `MAX_ATTEMPTS` | 5 | Attempts at one request, the first included |
| `RETRY_BASE_DELAY_SECONDS` | 1 | The first retry's delay, doubled each time |
| `RETRY_MAX_DELAY_SECONDS` | 60 | The longest delay, `Retry-After` included |
| `CONNECT_TIMEOUT_SECONDS` | 30 | Connecting, and waiting for a pooled connection: the library's connect and pool timeouts |
| `WRITE_TIMEOUT_SECONDS` | 30 | Sending a request's body: the library's write timeout |
| `STREAM_TIMEOUT_SECONDS` | 120 | Silence between two reads of a response, its status included: the library's read timeout |
| `SUMMARY_MAX_BYTES` | 4096 | One summary field, before `eventMaxBytes` cuts it further |
| `STOP_GRACE_SECONDS` | 5 | The loop's time to stop after a cancel, between requests; with a request in flight, the runner ends its process at once, which closes the connection |
| `STREAM_LINE_MAX_BYTES` | 16 MiB | One line of a response, counted as it arrives, beneath the library |
| `ERROR_BODY_MAX_BYTES` | 1 MiB | How much of an error's body is recorded and read |
| `LIBRARY_LOG_MAX_BYTES` | 2048 | One library warning passed to standard error |
| `SERVICE_FAILURE_CODES` | `server_error` | A failed response's codes that are retried |
| `TRANSCRIPT_HEADERS` | `retry-after`, `x-request-id` | Response headers the transcript keeps |
| `TRANSCRIPT_HEADER_PREFIXES` | `x-ratelimit-` | Response header prefixes the transcript keeps |
| `INSTRUCTIONS` | (text) | The runner's fixed instructions, before the character |

## Schemas

[`options.schema.json`](src/troupe_runner_openai/schemas/options.schema.json) and
[`errors.schema.json`](src/troupe_runner_openai/schemas/errors.schema.json). Each error code refuses `run/start`, so
no request is sent:

| Error | When |
|---|---|
| `openai.unknown-option` | an option the runner doesn't define, such as `endpoint` or `model` |
| `openai.invalid-options` | an option's value has the wrong shape |
| `openai.no-runtime` | `run/start` names no runtime, or one whose endpoint (one with no path, say) or model can't be used |
| `openai.insecure-endpoint` | a key, and plain `http` to another machine |
| `openai.credential-mismatch` | `run/start` and `TROUPE_RUNTIME_CREDENTIAL` disagree about whether there's a key |
| `openai.malformed-credential` | the key holds a character a request header can't carry, such as a line ending from a file or a letter outside ASCII |

## Fixtures

[`fixtures/responses/`](fixtures/responses) holds, for each run, the service's replies, their provenance, and the
events they map to. Recorded: a two-turn tool loop on OpenAI and one on local Ollama, and a rejected credential from
OpenAI with a deliberately invalid key. Derived from those, or built from OpenAI's shapes: a broken stream, a rate
limit, a server error, an incomplete response, a refusal, a failed response, a response in the wrong shape, and a
context-length refusal in a run told to compact, once with an old output to remove and once without.
[`tools/capture_openai.py`](tools/capture_openai.py) records new ones, and scrubs the key and the host's home.

## Tests

Tests drive the runner as a process against a fake endpoint, and every run sets low limits (`TEST_LIMITS`: 5 turns,
20,000 tokens): the test harness refuses one that doesn't. The live test runs a real service only when asked:

```console
TROUPE_LIVE_OPENAI=1 uv run pytest packages/troupe/tests/integration/test_openai_live.py -s
TROUPE_LIVE_OPENAI=1 TROUPE_LIVE_OPENAI_ENDPOINT=http://127.0.0.1:11434/v1 TROUPE_LIVE_OPENAI_MODEL=qwen3.5:4b \
  uv run pytest packages/troupe/tests/integration/test_openai_live.py -s
```

The first needs `OPENAI_API_KEY` and costs a few cents; the second runs on local Ollama, free.
