# troupe-runner-ollama

An actor runner for troupe that drives a model served by [Ollama](https://ollama.com), through Ollama's own
`/api/chat`, with troupe's own tool loop (#277). The model asks for tool calls; the runner carries each one out with
the [plugin SDK](../../packages/troupe-plugin-sdk/README.md)'s seven file tools, checked against the actor's declared
effects, and sends the result back. No Claude Code is involved, no credential is needed, a run costs nothing, and it
works offline.

The Ollama service it talks to is the actor's [runtime](../../docs/stagecraft/runtimes.md): troupe's built-in `ollama`
(`http://127.0.0.1:11434`) or one defined in config. The runtime gives the endpoint, and the model troupe resolves for
the run (the actor's `model`, then the person's `TROUPE_RUNTIME_<NAME>_MODEL`, then the runtime's). Both reach the
runner in `run/start`'s `runtime`, and nowhere else: the runner holds no endpoint of its own.

It speaks the [runner contract](../../contributing/runners.md) over standard input and output, imports nothing of
troupe's but the SDK, and talks to Ollama through [httpx2](https://github.com/pydantic/httpx2), pinned. It starts no
process. Ollama has to be running already, with the model pulled.

It comes as an extra of `troupe-run`, not with the base install: install `troupe-run[ollama]` (or `troupe-run[all]`),
as the [install page](../../docs/opening-night/install.md#runners-that-come-as-extras) shows. An actor on `ollama`
without it is refused, naming the extra.

[Try it with a model on your own machine](https://github.com/troupe-run/troupe/blob/main/docs/opening-night/first-performance.md#try-it-with-a-model-on-your-own-machine)
runs an actor on it in a new theatre. To add one to a theatre you have, then commit `.troupe` and perform it:

```sh
troupe config set actors.writer.runner=ollama actors.writer.runtime=ollama actors.writer.model=qwen3.5:4b 'actors.writer.effects.write=["**"]' 'actors.writer.expect=[]'
```

## Options

Every option is optional. Any option the runner doesn't define is refused (`ollama.unknown-option`), `endpoint` and
`model` included, since they're the runtime's. A value of the wrong shape is refused too (`ollama.invalid-options`),
naming the option.

| Option | Shape | Default | What it does |
|---|---|---|---|
| `maxTurns` | 1 to 1000 | 50 | The requests one run may make, counted across every part of a run that [paused](#pausing-mid-step). Reaching it ends the run with an `error` result |
| `contextLength` | a whole number of tokens, at most the model's maximum | 16384, or the model's maximum if smaller | The context window, sent as Ollama's `num_ctx` on every request. See [The context window](#the-context-window) |
| `temperature` | a number, 0 or more | Ollama's | Sent as `options.temperature` |
| `seed` | a whole number | Ollama's | Sent as `options.seed` |
| `think` | `true`, `false`, `low`, `medium` or `high` | Ollama's | Whether a thinking model thinks. The thinking is kept in the transcript only |

The runner reads nothing from its environment: not `OLLAMA_HOST`, not a proxy, not `TROUPE_RUNTIME_CREDENTIAL`.
Configuration comes only from `run/start`, so a run doesn't depend on who runs it. troupe resolves the runtime from
config and the person's environment, so `TROUPE_RUNTIME_OLLAMA_ENDPOINT` points the built-in runtime elsewhere for one
person, and `troupe config get --resolved runtimes.ollama` shows where it points and why.

## The runtime

troupe refuses first: config refuses an actor on this runner with no runtime, or with one that doesn't fit, naming the
runtimes that do, and `troupe perform` refuses one that a `TROUPE_RUNTIME_` variable makes stop fitting
(`runtime.unfit`). The runner checks again, and refuses `run/start`, before any request, when:

| Error | When | Fix |
|---|---|---|
| `ollama.no-runtime` | `run/start` carries no runtime | Name one for the actor: `troupe config set actors.<name>.runtime=ollama` |
| `ollama.invalid-runtime` | The runtime's endpoint has a path (Ollama's own API is at the root; an address ending `/v1` is its OpenAI-style API, for the `openai` runner), a port above 65535, or a host name part that's empty or over 63 characters | Set `runtimes.<name>.endpoint`, or `TROUPE_RUNTIME_<NAME>_ENDPOINT` |
| `ollama.credential-unsupported` | The runtime has a credential: the runner sends none | Name a runtime without one, such as `ollama`, or use a runner that sends a key |

An endpoint with a user name, password, query or fragment never reaches the runner: config refuses it, and so does the
runner contract's own pattern (`runner.invalid-params`).

**Any host is accepted.** A run sends the workspace's contents (whatever the model reads) to wherever the runtime's
endpoint points, and config lives in the repository. Restricting where a run may send them is policy's job, later.

## Before the run starts

Before it acknowledges `run/start`, the runner asks Ollama for its version and for the model, within 10 s for both, and
refuses the run, so it ends `could-not-start` with the reason, when:

| Error | When | Fix |
|---|---|---|
| `ollama.unreachable` | Nothing answers at the endpoint, or what answers isn't Ollama | Start Ollama (`ollama serve`), or point the runtime at it (`runtimes.<name>.endpoint`, or `TROUPE_RUNTIME_<NAME>_ENDPOINT`) |
| `runner.requirement-unmet` | Ollama is older than the runner needs, or reports a version the runner can't read | Upgrade Ollama |
| `ollama.model-not-found` | Ollama has no model of that name | `ollama pull <model>` |
| `ollama.model-without-tools` | Ollama doesn't list `tools` among the model's capabilities, or doesn't say what it can do | Use a model that can call tools |
| `ollama.invalid-options` | `contextLength` is above the model's maximum, which `/api/show` gives as `model_info["<architecture>.context_length"]` | Lower `contextLength` |

### What it requires

What the runner requires of the platform is published as data, in
[`requirements.json`](src/troupe_runner_ollama/requirements.json), beside its schemas: today, **Ollama 0.12.6 or
later**, the first that understands the `truncate` and `shift` fields (next section). An older Ollama ignores them and
cuts conversations silently, so it's refused with the contract's `runner.requirement-unmet`, whose details name the
requirement, what's wanted and what was found. How troupe's components declare what they require in general is
Decision #281.

## The context window

Ollama's window (`num_ctx`) is how much of the conversation the model can hold. By default, Ollama doesn't refuse a
conversation that outgrows it: it silently drops the start, which in a runner with its own tool loop is the actor's
character and direction, and its token counts don't show it. Checked against Ollama 0.40.14 on 2026-11-04: a prompt
of about 3,000 tokens in a 512-token window was answered, reporting 258 prompt tokens.

So the runner:

- **always sets the window**: `contextLength`, or 16384 tokens lowered to the model's maximum, never Ollama's own
  default, which differs between versions and machines. A larger window holds more, and needs more memory for its
  cache: raise `contextLength` for long tasks if the machine has it.
- **asks Ollama to refuse rather than cut**: every request sends `truncate` and `shift` as `false`. A conversation
  that outgrows the window is then refused with status 400 (`request (1226 tokens) exceeds the available context size
  (512 tokens), try increasing it`, in the [`context-overflow`](fixtures/ollama/context-overflow/answers.json)
  fixture), and the run ends with an `error` result holding Ollama's message, the window, and how to raise it.
- **ends the run when Ollama cuts an answer**: the runner sets no output limit (`num_predict`), so an answer that
  fills the window stops with `done_reason` `length`. The run ends with an `error` result, reason `output-limit`,
  naming the window and how to raise it, and isn't retried: the same request would be cut the same way. None of the
  cut answer's tool calls run; its text is still a `turn`. For a tool call it cut, Ollama 0.40.14 sends nothing of
  the call: the answer is one `done` line with no text and no `tool_calls`
  ([`cut-tool-call`](fixtures/ollama/cut-tool-call/answers.json); a cut text answer is
  [`cut-answer`](fixtures/ollama/cut-answer/answers.json)). A `num_predict` the model's Modelfile sets cuts answers
  the same way. Ollama 0.40.14 seemed to round the window up to a multiple of 256 tokens: windows of 1300 and 1400
  both cut at 1536.
- **keeps each tool result to a quarter of the window**, counted at 3 bytes per token: about 12 KB at 16384 tokens.
  It lowers the SDK's limits to fit (`Read`'s bytes, `Glob`'s paths, `Grep`'s matches), whose capped results say where
  they stopped and how to read on, and cuts anything still over, with a note saying it was cut to fit the window and
  how to narrow the call. One large file can't end a run.

Decision #279 settled this: an engine never loses or cuts content without the run saying so, and by default the run
ends.

### Compaction

An actor can opt in to compaction (`onContextFull: compact`, or the `compaction` policy, #310), and `run/start` then
says `onContextFull` `compact`. The runner still asks Ollama never to cut, and makes room itself, with the plugin
SDK's rules (`troupe_plugin_sdk.compaction`):

- **before a request** whose size is estimated over 85% of the window, and **after a refusal** if the estimate was
  wrong, it replaces old tool results with a short stub, oldest first, saying what was removed and to call the tool
  again if it's still needed. It keeps the call itself, and brings the request down to about half the window, so the
  next turn doesn't compact again at once. The estimate is in bytes, at 3 per token until Ollama reports a prompt
  count, then at the last request's rate.
- **never touched**: the character (the `system` message), the direction (the first `user` message), every
  `assistant` message with its thinking and tool calls, and the latest turn's tool results, which the model hasn't
  read yet.
- **each compaction is a `context` event**, kind `truncated`, by `runner`, with the conversation's message count
  before and after (equal: no message is removed) and how many bytes it removed. It sends no token counts, which it
  only estimates. The request after it goes in the transcript whole.
- **no model call**: nothing extra counts against `maxTurns`, and a request asked again after a refusal is the same
  turn.
- **when nothing is left to remove**, the run ends as it would without compaction, with `context-length`, saying
  compaction was on and found nothing more to remove.

[`context-compacted`](fixtures/ollama/context-compacted/events.json) is a real run compacting twice in a 4096-token
window, and [`context-compaction-exhausted`](fixtures/ollama/context-compaction-exhausted/events.json) one that
can't.

## What it sends Ollama

Each request is a streamed `/api/chat` request: the conversation's messages, the SDK's seven tools as function tools
(their descriptions name the run's scratch directory), `num_ctx`, `truncate` and `shift` `false`, and the options that
are set. The first request's messages are the character, as a `system` message when the actor has one, and the
direction, as a `user` message. After each answer with tool calls, the runner adds the answer (its text, its thinking
and its calls, as Ollama gave them) and one `tool` message per call, naming the tool, holding the SDK's output, error
or not. A call Ollama gives no id gets `call-<request>-<position>`.

### How it reaches Ollama

The runner sends each request's exact bytes through httpx2, and decides everything httpx2 would otherwise decide:

- It follows no redirect. A redirect from a chat request ends the run (`other`), and one from the preflight is
  `ollama.unreachable`.
- It reads nothing from the environment: no proxy (`HTTP_PROXY`, `ALL_PROXY` and the rest), no `.netrc` login and no
  certificate variable, and it sends no credential.
- An `https` endpoint is checked against Python's default TLS context (`ssl.create_default_context()`).
- httpx2 retries nothing and keeps no connection open between requests. Retries are the runner's own (see
  [Retries](#retries)), and its timeouts are the named settings below.
- It asks for answers unencoded and reads each line as Ollama sent it, so the transcript holds Ollama's own bytes.

The [`ollama` package](https://github.com/ollama/ollama-python) isn't used. Its API can't send `truncate` and `shift`,
changes the SDK's tool schemas, and drops the cached prompt count and tool-call ids (#332).

The run ends when an answer has no tool call (`ok`, with the answer's text, or `(no text)`), when `maxTurns` requests
have been made (`error`), when Ollama cuts an answer (`error`, `output-limit`), or when Ollama refuses (`error`).

## Run events

| From Ollama | Run event |
|---|---|
| the preflight's version, and the runtime's model | `init`: engine `ollama`, its version and the model; the seven tools; `effects` `checked` |
| an answer's `model`, when it isn't the one asked for | `served_model`, the first time that model answers, before the answer's other events |
| an answer's text, once its last line has come | one `turn` (`assistant`), when the text isn't empty |
| an answer's thinking | none: the transcript keeps it |
| each tool call | `tool_call` and `tool_result`, from the SDK |
| a request made again | `retry` (see [Retries](#retries)) |
| `done_reason` `length` | `result` `error`, reason `output-limit`; none of that answer's calls run |
| the run's end | one `result`, with `turns` (the requests made), the duration, and `usage` |

Each answer's `prompt_eval_count` is its whole prompt, including the tokens Ollama took from its cache, which it
reports as `prompt_eval_cached_count` (a second request sent the same 78-token prompt reports 78, with 77 cached).
`usage.cacheReadTokens` is the sum of each answer's `prompt_eval_cached_count`, `inputTokens` the sum of its
`prompt_eval_count` less that, and `outputTokens` the sum of its `eval_count`, so a run's whole input is
`inputTokens + cacheReadTokens`, as the runner contract means them. When any answer leaves out its cached count,
nothing is subtracted and `cacheReadTokens` is left out: the cached tokens stay in `inputTokens`. A counter no answer
reported is left out too. There's no `cacheWriteTokens`: Ollama reports nothing that maps to it. A run reports no cost:
nothing tells the runner a price.

## The transcript

The runner holds the conversation, so the transcript is the exchange as it happened, each record verbatim and once:

1. the first request's body, exactly as sent, kind `sent`;
2. before each later request, each message the runner added to the conversation (the answer, then its `tool`
   messages), encoded exactly as it is inside that request, kind `sent`;
3. every line of every answer, and every error body, kind `received`.

The runner accepts the contract's `transcript-kinds` capability to label them
([contributing/runners.md](../../contributing/runners.md#record-kinds)). Offered no capability (a troupe from before
it), it sends the same records without a kind.

Request *n* is the first request's messages, followed by every message recorded under 2 up to it, with the first
request's other fields. Re-sent history isn't recorded again, so a transcript grows with the run, not its square.

## Retries

A request is made again, up to 3 attempts, after 1 s and then 2 s, when the connection fails, drops before the
answer's last line, or sends a line that isn't a JSON object (`network`), when the stream is silent for 300 s
(`network`; Ollama sends nothing while it loads a model), or on status 500, 502, 503 or 504 (`server`). Each retry is a
`retry` event. Any other status, and an `error` line in a stream, end the run with an `error` result at once.

Every `error` result gives its `reason`: a 400 saying the request exceeds the available context size is
`context-length` (only then does the message name the window), 401 or 403 `authentication`, 404 `configuration`,
any other status `other`, an `error` line `engine`, `maxTurns` reached `turn-limit`, retries spent the last retry's
reason (`network` or `server`), and the runner's own failure `runner`. A cut answer (`done_reason` `length`) is
`output-limit`.

## Pausing mid-step

The runner accepts the contract's `resume` capability. When `run/start` offers pausing tools (`pausing`, for an actor
whose `tools` lists any of `wait`, `wait-until`, `ask` and `wait-for`), it offers each to the model after the file tools, and `init`'s `tools`
names them too. A call is checked against the tool's declared inputs, so `{"for": "soon"}` is an error result the model
can correct, and nothing pauses.

A valid call pauses the run once the answer's other calls have run. A second pausing call in the same answer isn't run:
its result is an error saying only one is taken per turn. The runner then writes its conversation to `pausing`'s path
(every message as it would send it next, the requests made, the turn, and the tool results compaction may stub), and
sends a `paused` result naming the call, with this part's turns and usage and no outputs. It makes no further request.

Started again with `resume`, it reads that conversation, refusing `run/start` with `runner.invalid-params` if it isn't
one it wrote, before anything is sent. It sends `init` and the paused call's `tool_result`, from `resume.seq`, then
makes its next request: every earlier message byte for byte as before, then a `tool` message naming the tool and
holding the call's result. `maxTurns` counts requests across both parts. See the
[runner guide](../../contributing/runners.md) for the contract's side.

## How a run ends

`run/cancel`, end of input, and `shutdown` each stop the run at once: the request in flight is closed, no further tool
call is carried out, and nothing is sent after the answer to `run/cancel` or `shutdown`. The runner exits within 2 s,
with code 0. It exits 1 only when it fails itself, after a `log` error and an `error` result.

## Limits

Each is a named setting in [`defaults.py`](src/troupe_runner_ollama/defaults.py). The bytes taken to make a token
(`BYTES_PER_TOKEN`, 3), and the shares at which a run told to compact does so and how far, are the plugin SDK's, in
its `defaults.py`, because every runner that holds its own conversation uses them.

| Setting | Default | What it limits |
|---|---|---|
| `MAX_TURNS` | 50 | Requests per run without `maxTurns` |
| `MAX_TURNS_LIMIT` | 1000 | The largest `maxTurns` |
| `DEFAULT_CONTEXT_LENGTH` | 16384 | The window without `contextLength`, lowered to the model's maximum |
| `TOOL_OUTPUT_SHARE` | 0.25 | The share of the window one tool result may take |
| `GLOB_PATH_BYTES` | 64 | The bytes one `Glob` path is taken to need |
| `GREP_MATCH_BYTES` | 128 | The bytes one `Grep` match is taken to need |
| `READ_NOTE_BYTES` | 128 | Room kept in a tool result's budget for the SDK's note saying where a capped `Read` stopped |
| `PREFLIGHT_TIMEOUT_SECONDS` | 10 | The whole preflight: both requests share one deadline, as httpx2's timeout for each |
| `STREAM_IDLE_TIMEOUT_SECONDS` | 300 | A stream's silence before it's retried: httpx2's connect, write and read timeout for a chat request |
| `LINE_MAX_BYTES` | 16 MiB | The longest line read from Ollama |
| `RETRY_MAX_ATTEMPTS` | 3 | Attempts per request, the first included |
| `RETRY_DELAY_SECONDS` | 1 | The first retry's delay, doubled for each later one |
| `STOP_GRACE_SECONDS` | 2 | How long the runner waits for its loop to stop before exiting |
| `SUMMARY_MAX_BYTES` | 4096 | One summary field of an event, before `eventMaxBytes` |

## Schemas

[`options.schema.json`](src/troupe_runner_ollama/schemas/options.schema.json) and
[`errors.schema.json`](src/troupe_runner_ollama/schemas/errors.schema.json), installed with the package, fill the
contract's extension points. The options parser and the schema accept exactly the same options (a hypothesis test
checks).

## Fixtures

[`fixtures/ollama/`](fixtures/ollama/) holds real exchanges with Ollama 0.40.14, each with its provenance:

- captured by [`tools/capture_ollama.py`](tools/capture_ollama.py): `success-with-tools`, `refused-by-effects`,
  `thinking`, `context-overflow`, `context-compacted`, `context-compaction-exhausted`, `cut-answer`, `cut-tool-call`,
  `model-not-found` and `no-tools-capability`;
- hand-written from `success-with-tools`, with a failure put in front: `server-retries`, `network-retries` and
  `stream-error`.

Each holds what Ollama answered (`preflight.json`, `answers.json`) and what the runner sent for it (`transcript.jsonl`,
each line a record and its kind as troupe stores it, and `events.json`), recorded and then reviewed by hand. The tests replay each through the runner against a fake Ollama and
check it sends exactly that. To capture again, with Ollama running on this machine:

```console
uv run python plugins/runner-ollama/tools/capture_ollama.py --list
uv run python plugins/runner-ollama/tools/capture_ollama.py success-with-tools
```

It needs no credential, refuses an Ollama that isn't on this machine, and replaces host paths with `<workspace>` and
`<scratch>`.

## Tests

The tests run against a fake Ollama (`tests/fake_ollama.py`), a loopback HTTP server that plays scripted answers, so
they need no Ollama and run on Linux, macOS and Windows. A test against a real model runs only when asked:
`TROUPE_LIVE_OLLAMA=1`, with `TROUPE_LIVE_OLLAMA_MODEL` naming the model (`packages/troupe/tests/integration/test_ollama_live.py`).
