---
title: Config schema
description: The full config schema, generated from its JSON Schema.
status: written
prerelease: true
---

A theatre's config is a set of files under `.troupe/`, one kind of file per kind of config, and each kind has a
JSON Schema. This page lists them.

- **JSON Schema is the source.** Every file troupe reads or writes has a JSON Schema in troupe's `protocol/`, and
  troupe's own types are generated from it, so the schema and the code can't disagree.
- **One schema per kind of file.** The filename is the identity, so `actors/tester.yaml` (with `actors/tester.md`
  for its character) is the actor `tester`.
- **Every config file names its schema twice:** with a `# yaml-language-server: $schema=` comment and a `$schema:`
  key, both naming it at troupe.run by major version, such as
  `https://troupe.run/protocol/0/config/actor.schema.json`, so your editor can complete and check the file as you
  type ([website#30](https://github.com/troupe-run/website/issues/30) serves them).
- **Schemas are strict.** Every object is closed and every value is typed, so a misspelt key or a value of the
  wrong kind is an error that names it, never ignored.
- **An actor's options are its runner's.** Each runner publishes a schema for its options, and `troupe config set`
  checks an actor's options against it.
- **A runtime's file holds only what config sets.** [Point actors at a service](../stagecraft/runtimes.md) says
  how troupe resolves a runtime, and what it refuses when one doesn't fit the actor's runner.

## The schema

<!-- generated: config (from protocol/schemas/config/; regenerate with `uv run scripts/docs_reference.py`) -->
### Actor

One actor's config file, .troupe/actors/<name>.yaml. The file's name is the actor's name. Its character, when it has one, is the whole of .troupe/actors/<name>.md. troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it: its URL on troupe.run, by the protocol's major version. troupe writes it. |
| `runner` | string | Yes | The runner that runs this actor, by name. |
| `options` | object (an extension point, filled by the runner's options schema) | No | The runner's own options, passed to it unchanged. Absent means {}. An extension point: the runner's published options schema fills it, and without one only {} validates. |
| `expect` | list of string | Yes | Files, relative to the theatre's root, that a run must create or change: each must exist after the run, and differ from before it, and each must match a write or move pattern in effects. A file named twice is checked once. An empty list means no file has to change; the run's changes are still audited against its effects. It has to be written. |
| `effects` | object (Declared effects) | No | What this actor's runs may change: write, delete and move, each a list of patterns relative to the theatre's root. Absent declares nothing, so the actor is read-only. Every path in expect must match a write or move pattern. After each run, troupe audits every change in the workspace against it. Not enforcement: only a stage that enforces effects contains a run. |
| `outputs` | object (Outputs) | No | What this actor's runs hand on to later steps, by name: each a type declaration, required unless it says required: false, with an optional description. The agent sets each with troupe's Output tool, checked against its type, and the run fails if a required one isn't set. A later step's with can name one ({step: <id>, output: <name>}). Needs a runner that offers the step tools. Absent: the actor declares none. |
| `workspace` | one of `"worktree"`, `"theatre"` | No | Where a run works. worktree, the default when absent: the run's own git worktree at HEAD, under .troupe/local/worktrees/, whose changes reach the theatre only when they're kept at its gate (see approvers) or accepted. theatre: the theatre itself, so what the run writes lands among your files at once. |
| `approvers` | list of one of `"troupe"`, `"director"` | No | Who may let a worktree run's work through, in order: troupe keeps the changes by itself when they apply cleanly and passes otherwise; director, held by whoever runs troupe, gets a cue and answers it with troupe approve or troupe reject. Absent means troupe, then director. The list ends with director, troupe can come only first, and each role is named once. Not for an actor whose workspace is theatre. |
| `onContextFull` | one of `"fail"`, `"compact"` | No | What this actor's runs do when their engine's context fills. fail, the default when absent: the run ends with reason context-length, and nothing it was told is lost. compact: the run compacts its conversation and carries on, which changes what the model sees; each compaction is recorded with the run's events. Policy can turn compaction on for every actor that doesn't say fail (TROUPE_POLICY_COMPACTION=all), or forbid it (none). |
| `env` | list of string or object (Passed variable) | No | The environment variables this actor's runs pass from troupe perform's environment to the runner, and so to the tools it runs, by name: for example VIRTUAL_ENV or GITHUB_TOKEN. Names only, never values: each run takes the value from the environment of whoever performs it. A name that isn't set there, or is empty, isn't passed, and the run's start records it as unset. Each passed value is masked as [credential] in everything troupe keeps from the run, as the runtime's key is, unless the item is {name, mask: false}, for a value that isn't secret, such as CI=1. This actor's list wins whole over the theatre's env and TROUPE_SETTING_RUNNER_ENV; [] passes none. Absent: the theatre's env, else TROUPE_SETTING_RUNNER_ENV, else none. Policy can forbid names (TROUPE_POLICY_RUNNER_ENV_ALLOWED, TROUPE_POLICY_RUNNER_ENV_FORBIDDEN) and mask: false (TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV). |
| `tools` | list of string | No | The tools this actor's runs are offered to call mid-step, each a tool's name, listed once: calling one pauses the run until the tool's time, or until someone answers an ask's question, and troupe resume or troupe answer carries the same run on with the tool's result. In this release wait, wait-until, ask and wait-for can be listed. Absent: none. Only for a runner that can resume a run; perform refuses the actor otherwise. A flow's tool steps don't need it. |
| `questions` | object (Questions) | No | How a question this actor's agent asks mid-step, with ask, is asked: these win over the theatre's questions settings, and a call's own to wins over this to. A flow's ask step doesn't read them. Absent: the theatre's settings, else troupe's built-in defaults. |
| `waitFor` | object (Wait for) | No | How long a wait-for this actor's agent calls mid-step waits for its pull request transition: these win over the theatre's waitFor settings. A flow's wait-for step doesn't read them. Absent: the theatre's settings, else no limit. |
| `runs` | object (Run limits) | No | The limits this actor's runs are held to: these win over the theatre's runs, and a flow step's runs and troupe perform --timeout win over these. Absent: the theatre's, else the environment's, else troupe's built-in defaults. |
| `runtime` | string | No | The runtime this actor's runs talk to, by name: one of troupe's built-in runtimes or one in config. Only for a runner that takes a runtime; required by one that needs it. |
| `model` | string | No | The model this actor's runs use. It overrides the person's TROUPE_RUNTIME_<NAME>_MODEL, which overrides the runtime's model in config. Only with a runtime. |

### Flow

One flow's config file, .troupe/flows/<name>.yaml: steps performed one after another as one performance, each an actor building on the work before it or a tool troupe runs itself, such as a wait or a question. It may declare typed inputs, given when it's performed, which a tool step's with can name. The file's name is the flow's name, which no actor may share. troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. |
| `inputs` | object (Inputs) | No | The flow's typed inputs, by name, each a type declaration (value.schema.json). Every input is required: troupe perform <flow> --input <name>=<value> gives each one, parsed by its type, and the performance's start records them. Absent: the flow takes no inputs. |
| `steps` | list of object (Actor step) or object (Ask step) or object (Wait-for step) or object (Tool step) | Yes | The flow's steps, in the order they run. Each names an actor config defines that works in its own worktree, or a tool. The same actor or tool may appear more than once. |

### Runtime

One runtime's config file, .troupe/runtimes/<name>.yaml: a service a runner talks to. The file's name is the runtime's name. It holds only what the theatre's config sets: a built-in runtime's other fields are troupe's defaults, and the person's environment overrides any of them (TROUPE_RUNTIME_<NAME>_ENDPOINT, _MODEL, _CREDENTIAL_ENV, _ENGINE). troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. |
| `endpoint` | string | No | The base URL the runner's API is served under: http or https, a host and an optional port and path, with no user info, query or fragment. The runner adds its own paths. Required for a runtime that isn't built in, and refused for an in-process built-in (mistralrs), which loads its model in the runner's own process. |
| `model` | string | No | The model a run uses when its actor sets none, as the service names it. |
| `credential` | object (Credential) | No | Where the runtime's credential comes from. Never the credential itself: config is committed, so it holds only a reference. |
| `engine` | one of `"claude"`, `"lm-studio"`, `"ollama"`, `"llama.cpp"` | No | What serves the endpoint: claude, lm-studio, ollama or llama.cpp. A runner that needs the service's quirks reads it, such as the anthropic runner, which counts LM Studio's cached input differently from Claude's API and Ollama; others ignore it. The built-in anthropic runtime's is claude and ollama's is ollama. Leave it unset when none fits: a runner then assumes nothing about the service. |
| `prices` | object (Prices) | No | What each model costs at this service, by the model's name exactly as a run names it, in US dollars per million tokens. A runner whose service reports no cost estimates one from the run's model's price, marked as an estimate; a model with no price gets none. Set a rate for every kind of token the service's runs use, cacheRead and cacheWrite included (0 for a kind it doesn't charge for), or runs that use it get no estimate. In a config set path, a model's name that holds a dot goes in brackets: runtimes.openai.prices[gpt-4.1]. |

### Source

One signal source's config file, .troupe/sources/<name>.yaml: the outside system a source plugin watches, such as GitHub. The file's name is the source's name, which must be one troupe knows (github). It holds only what the theatre's config sets: the built-in source's other fields are troupe's defaults, and the person's environment overrides any of them (TROUPE_SOURCE_<NAME>_ENDPOINT, _CREDENTIAL_ENV, _CREDENTIAL_LOGIN). troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. |
| `endpoint` | string | No | The base URL of the system's API: http or https, a host and an optional port and path, with no user info, query or fragment. The built-in github source's is https://api.github.com; GitHub Enterprise's is https://<host>/api/v3. |
| `credential` | object (Credential) | No | Where the source's credential comes from. Never the credential itself: config is committed, so it holds only references. troupe reads it when it checks the source, and never writes its value anywhere. |

### Theatre

The theatre's settings file, .troupe/theatre.yaml: settings that apply across the whole theatre. Where a step or an actor can also set one, the theatre's value is the default they override, and troupe's built-in default applies when none of them sets it. troupe writes this file from the theatre's config events when the theatre has any setting, and every field is set with troupe config set theatre.<field>.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. Absent: editors can't find the schema. |
| `questions` | object (Questions) | No | How the theatre's questions are asked. Absent: each question's own settings, else troupe's built-in defaults. |
| `env` | list of string or object (Passed variable) | No | The environment variables every actor's runs pass to their runner and its tools, by name, when the actor's own env doesn't say: for example GITHUB_TOKEN. Names only, never values. An item may be {name, mask: false} to pass a value that isn't secret unmasked. An actor's env wins whole over this list. Absent: TROUPE_SETTING_RUNNER_ENV, else none. |
| `waitFor` | object (Wait for) | No | How long a wait-for waits for its pull request transition when its step, or an agent's actor, doesn't say, before troupe resume fails it. Absent: no limit. |
| `runs` | object (Run limits) | No | The limits every actor's runs are held to when the actor, or its flow step, doesn't say: an actor's or a step's runs, and troupe perform --timeout, win over these, and these win over the environment's TROUPE_SETTING_RUN_ variables. Absent: the environment's, else troupe's built-in defaults. |
<!-- end generated: config -->
