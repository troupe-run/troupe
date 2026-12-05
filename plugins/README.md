# plugins

Out-of-process plugins: actor runners, signal sources, stages, guests and notification channels. **They run over JSON-RPC, ours
included**, so a stage that can enforce declared effects can enforce them on a plugin, and a plugin can be written
in any language (decision [#37](https://github.com/troupe-run/troupe/issues/37)). Running out of process isn't a
sandbox by itself: what a plugin can touch is up to the stage it runs on, and policy (decision
[#3](https://github.com/troupe-run/troupe/issues/3)).

Rules for everything in this directory:

- **A plugin is a separate process** that troupe starts and talks to with JSON-RPC over stdio. The messages are
  defined in [`protocol/`](../protocol/). A containerised plugin is the same thing, run inside `docker run`.
- **A plugin imports only the plugin SDK, never `troupe`.** It sees troupe exactly as a third party would, so
  first-party plugins prove the contract is complete. The [plugin SDK](../packages/troupe-plugin-sdk/README.md)
  (`troupe-plugin-sdk`) holds the runner contract's types, which core uses too, the code a runner uses to carry
  out a model's tool calls, and the actor's declared effects as `run/start` carries them, with the seam a runner
  plugs its own way of applying them into. Import-linter contracts (`plugins import nothing from troupe`, and `plugins are
  independent of each other`) enforce it, `scripts/plugin_imports.py` fails when a plugin is missing from them, and
  `scripts/check.py` fails when any breaks.
- **Each plugin is self-contained:** its own `pyproject.toml` (or its language's equivalent), tests and, where it
  needs one, a container image. That lets it move to its own repository later with its history
  (`git filter-repo`).

Adapters bundled with troupe (storage, version control, built-in identity sources) are not plugins. They live
under [`packages/`](../packages/) and run direct, in process, because they ship with core and sit deep in the
house. #37 gives every port a JSON-RPC transport too, so an adapter acquired by config runs as a plugin
([#38](https://github.com/troupe-run/troupe/issues/38)).

| Plugin | What it is |
|---|---|
| [`runner-anthropic/`](runner-anthropic/README.md) | An actor runner for the Anthropic Messages API, on Claude's API or a local engine that serves it: troupe's own tool loop through the `anthropic` package, each call checked against the actor's effects, its service and key from the actor's runtime, and a guard against engines that cut a full context silently. It comes as troupe-run's `anthropic` extra ([#415](https://github.com/troupe-run/troupe/issues/415)) |
| [`runner-claude-code/`](runner-claude-code/README.md) | An actor runner for Claude Code: runs `claude -p` in the workspace and maps its stream-json onto run events. It comes with troupe-run's base install ([#55](https://github.com/troupe-run/troupe/issues/55)) |
| [`runner-ollama/`](runner-ollama/README.md) | An actor runner for a model served by Ollama: drives Ollama's own `/api/chat` with troupe's own tool loop, each call checked against the actor's effects, its service from the actor's runtime. It comes as troupe-run's `ollama` extra ([#277](https://github.com/troupe-run/troupe/issues/277)) |
| [`runner-mistralrs/`](runner-mistralrs/README.md) | An in-process actor runner: loads a GGUF model inside its own process with mistral.rs's `mistralrs`, with troupe's own tool loop, each call checked against the actor's effects, its model from the built-in in-process runtime. No server, no network. It comes as troupe-run's `mistralrs` extra ([#414](https://github.com/troupe-run/troupe/issues/414)) |
| [`runner-openai/`](runner-openai/README.md) | An actor runner for OpenAI's Responses API, or any service that serves it: troupe's own tool loop, each call checked against the actor's effects, its service and key from the actor's runtime. It comes as troupe-run's `openai` extra ([#162](https://github.com/troupe-run/troupe/issues/162)) |
| [`runner-scripted/`](runner-scripted/README.md) | A deterministic actor runner for tests: plays a script or replays a recording, so every run outcome can be produced on demand. It comes with troupe-run's base install (decision [#16](https://github.com/troupe-run/troupe/issues/16)) |
| [`source-github/`](source-github/README.md) | A signal source for GitHub and GitHub Enterprise: reports whether a pull request has been opened, become ready, been blocked, merged or closed, from one GraphQL query per check, built on the plugin SDK and the standard library alone. It comes with troupe-run's base install ([#656](https://github.com/troupe-run/troupe/issues/656)) |

How to run an actor on each runner is on
[Your first performance](https://github.com/troupe-run/troupe/blob/main/docs/opening-night/first-performance.md), one
section per runner. How to write a runner is in [contributing/runners.md](../contributing/runners.md), and a signal
source in [contributing/sources.md](../contributing/sources.md).
