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

One actor's config file, .troupe/actors/<name>.yaml. The file's name is the actor's name: lowercase letters, digits and -, starting with a letter, at most 64. Actors, roles and flows share one set of names, the built-in director included, and troupe, discard and stop are reserved. Its character, when it has one, is the whole of .troupe/actors/<name>.md. troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it: its URL on troupe.run, by the protocol's major version. troupe writes it. |
| `runner` | string | Yes | The runner that runs this actor, by name. |
| `options` | object (an extension point, filled by the runner's options schema) | No | The runner's own options, passed to it unchanged. Absent means {}. An extension point: the runner's published options schema fills it, and without one only {} validates. |
| `expect` | list of string | Yes | Files, relative to the theatre's root, that a run must create or change: each must exist after the run, and differ from before it, and each must match a write or move pattern in effects. A file named twice is checked once. An empty list means no file has to change; the run's changes are still audited against its effects. It has to be written. |
| `effects` | object ([Declared effects](#declared-effects)) | No | What this actor's runs may change: write, delete and move, each a list of patterns relative to the theatre's root. Absent declares nothing, so the actor is read-only. Every path in expect must match a write or move pattern. After each run, troupe audits every change in the workspace against it. Not enforcement: only a stage that enforces effects contains a run. |
| `outputs` | object ([Outputs](#outputs)) | No | What this actor's runs hand on to later steps, by name: each a type declaration, required unless it says required: false, with an optional description. The agent sets each with troupe's Output tool, checked against its type, and the run fails if a required one isn't set. A later step's with can name one ({step: <id>, output: <name>}). Needs a runner that offers the step tools. Absent: the actor declares none. |
| `workspace` | one of `"worktree"`, `"theatre"` | No | Where a run works. worktree, the default when absent: the run's own git worktree at HEAD, under .troupe/local/worktrees/, whose changes reach the theatre only when its flow lands them, through troupe's landing check, or when they're accepted. theatre: the theatre itself, so what the run writes lands among your files at once. |
| `roles` | list of string | No | The roles this actor holds, each a role the theatre declares, named once. A built-in role, such as director, is the theatre's to give people, never an agent's. A step whose performer is a role an agent holds runs that agent, and config refuses any change that gives such a role a second agent or a person, or, while people are configured, leaves it with nobody. A role a step names that no agent holds makes it a person's step. A role no step names may be held by any number of agents and people. Absent, or empty: the actor holds no role. |
| `onContextFull` | one of `"fail"`, `"compact"` | No | What this actor's runs do when their engine's context fills. fail, the default when absent: the run ends with reason context-length, and nothing it was told is lost. compact: the run compacts its conversation and carries on, which changes what the model sees; each compaction is recorded with the run's events. Policy can turn compaction on for every actor that doesn't say fail (TROUPE_POLICY_COMPACTION=all), or forbid it (none). |
| `env` | list of string or object ([Passed variable](#passed-variable)) | No | The environment variables this actor's runs pass from troupe perform's environment to the runner, and so to the tools it runs, by name: for example VIRTUAL_ENV or GITHUB_TOKEN. Names only, never values: each run takes the value from the environment of whoever performs it. A name that isn't set there, or is empty, isn't passed, and the run's start records it as unset. Each passed value is masked as [credential] in everything troupe keeps from the run, as the runtime's key is, unless the item is {name, mask: false}, for a value that isn't secret, such as CI=1. This actor's list wins whole over the theatre's env and TROUPE_SETTING_RUNNER_ENV; [] passes none. Absent: the theatre's env, else TROUPE_SETTING_RUNNER_ENV, else none. Policy can forbid names (TROUPE_POLICY_RUNNER_ENV_ALLOWED, TROUPE_POLICY_RUNNER_ENV_FORBIDDEN) and mask: false (TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV). |
| `tools` | list of string | No | The tools this actor's runs are offered to call mid-step, each a tool's name, listed once: calling one pauses the run until the tool's time, or until someone answers an ask's question, and troupe resume or troupe answer carries the same run on with the tool's result. In this release wait, wait-until, ask and wait-for can be listed. Absent: none. Only for a runner that can resume a run; perform refuses the actor otherwise. A flow's tool steps don't need it. |
| `questions` | object ([Actor's questions](#actors-questions)) | No | How a question this actor's agent asks mid-step, with ask, is asked: these win over the theatre's questions settings, and a call's own to wins over this to. A flow's ask step doesn't read them. Absent: the theatre's settings, else troupe's built-in defaults. |
| `waitFor` | object ([Actor's wait for](#actors-wait-for)) | No | How long a wait-for this actor's agent calls mid-step waits for its pull request transition: these win over the theatre's waitFor settings. A flow's wait-for step doesn't read them. Absent: the theatre's settings, else no limit. |
| `runs` | object ([Run limits](#run-limits)) | No | The limits this actor's runs are held to: these win over the theatre's runs, and a flow step's runs and troupe perform --timeout win over these. Absent: the theatre's, else the environment's, else troupe's built-in defaults. |
| `runtime` | string | No | The runtime this actor's runs talk to, by name: one of troupe's built-in runtimes or one in config. Only for a runner that takes a runtime; required by one that needs it. |
| `model` | string | No | The model this actor's runs use. It overrides the person's TROUPE_RUNTIME_<NAME>_MODEL, which overrides the runtime's model in config. Only with a runtime. |

#### Declared effects

The effects an actor declares in config. Each list is optional, and absent declares nothing.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `write` | list of string | No | Where a run may create or change files (Write and Edit). |
| `delete` | list of string | No | Where a run may remove files. Declared apart from write, because it's more destructive. |
| `move` | list of string | No | Where a run may move or rename files: both the source and the destination must match. |

#### Outputs

What this actor's runs hand on to later steps, by name: each a type declaration, required unless it says required: false, with an optional description. The agent sets each with troupe's Output tool, checked against its type, and the run fails if a required one isn't set. A later step's with can name one ({step: <id>, output: <name>}). Needs a runner that offers the step tools. Absent: the actor declares none.

Under each name you give: [output declaration](value-types.md#output-declaration).

#### Passed variable

A variable's name, and whether troupe masks its value: mask: false passes it unmasked, for a value that isn't secret, such as CI=1, which is too short to mask. Policy can forbid it (TROUPE_POLICY_ALLOW_UNMASKED_RUNNER_ENV).

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `name` | string | Yes | The variable's name. |
| `mask` | boolean | Yes | false: pass the value unmasked. true: the same as listing the name alone. |

#### Actor's questions

How a question this actor's agent asks mid-step, with ask, is asked: these win over the theatre's questions settings, and a call's own to wins over this to. A flow's ask step doesn't read them. Absent: the theatre's settings, else troupe's built-in defaults.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `to` | string | No | The role the agent's question goes to when its call doesn't name one: a role the theatre declares, whether or not anyone holds it. Absent: the theatre's questions.to, else director. |
| `timeout` | string | No | How long the agent's question waits for an answer before troupe resume does what onTimeout says: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit whatever the theatre sets. Never from the call. Absent: the theatre's questions.timeout, else no limit. |
| `onTimeout` | one of `"recommendation"`, `"fail"` | No | What troupe resume does once the agent's question's deadline has passed unanswered. recommendation: troupe takes the question's recommendation, which an agent's question always has, and carries the agent on with it; fail: the step fails, and the performance with it. Never from the call. Absent: the theatre's questions.onTimeout, else fail. |

#### Actor's wait for

How long a wait-for this actor's agent calls mid-step waits for its pull request transition: these win over the theatre's waitFor settings. A flow's wait-for step doesn't read them. Absent: the theatre's settings, else no limit.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `timeout` | string | No | How long the agent's wait-for waits before troupe resume does what onTimeout says: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit whatever the theatre sets. Never from the call. Absent: the theatre's waitFor.timeout, else no limit. |
| `onTimeout` | one of `"fail"` | No | What troupe resume does once the agent's wait-for's deadline has passed and its transition hasn't been seen. fail: the step fails, and the performance with it; a wait-for has no recommendation to take. Never from the call. Absent: the theatre's waitFor.onTimeout, else fail. |

#### Run limits

The limits an actor's run is held to. Each field resolves on its own, nearest first: troupe perform --timeout (the run timeout only), the flow step's runs, the actor's, the theatre's, the environment's TROUPE_SETTING_RUN_ variable, else troupe's built-in default. Policy can cap each one. Every run records each limit's value and where it came from.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `timeout` | string | No | How long a run may go on before it's cancelled and ends timed-out: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. Set by TROUPE_SETTING_RUN_TIMEOUT in the environment. Built-in default: 1h. |
| `startTimeout` | string | No | How long a runner has to start and answer the handshake before the run ends could-not-start: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. Set by TROUPE_SETTING_RUN_START_TIMEOUT in the environment. Built-in default: 30s. |
| `silenceAnnounce` | string | No | How long a run may go without an event before troupe says it has been silent: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. Set by TROUPE_SETTING_RUN_SILENCE_ANNOUNCE in the environment. Built-in default: 30s. |
| `cancelGrace` | string | No | How long a runner has to exit after it's asked to stop before its process tree is killed: a duration such as 10s, 30s or 2m, at least 10s, which every runner's own stop of its engine assumes. Set by TROUPE_SETTING_RUN_CANCEL_GRACE in the environment. Built-in default: 10s. |
| `transcriptMax` | string | No | The largest transcript a run may produce before it's stopped and fails: a size such as 512KiB, 64MiB or 2GiB: a whole number and B, KiB, MiB or GiB, larger than zero. Set by TROUPE_SETTING_RUN_TRANSCRIPT_MAX in the environment. Built-in default: 1GiB. |
| `stderrMax` | string | No | How much of a runner's standard error is kept, the first and last halves of it: a size such as 512KiB, 64MiB or 2GiB: a whole number and B, KiB, MiB or GiB, larger than zero. Set by TROUPE_SETTING_RUN_STDERR_MAX in the environment. Built-in default: 1MiB. |
| `failFastOnAuthRetry` | boolean | No | Whether a retry because the engine couldn't authenticate cancels the run at once, so it fails rather than retrying with a credential that won't work. Set by TROUPE_SETTING_RUN_FAIL_FAST_ON_AUTH_RETRY (true or false) in the environment. Built-in default: true. |

### Flow

One flow's config file, .troupe/flows/<name>.yaml: a map of steps by id, performed as one performance from its start, each step going on to the one its next names: an actor building on the work before it, or a tool troupe runs itself, such as a wait or a question. It may declare typed inputs, given when it's performed, which a tool step's with can name. The file's name is the flow's name. Actors, roles and flows share one set of names, the built-in director included, and troupe, discard and stop are reserved. troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. |
| `inputs` | object ([Inputs](#inputs)) | No | The flow's typed inputs, by name, each a type declaration (value.schema.json). Every input is required: troupe perform <flow> --input <name>=<value> gives each one, parsed by its type, and the performance's start records them. Absent: the flow takes no inputs. |
| `start` | string | No | The id of the step the flow starts at. Required when the flow has more than one step. Absent: the flow has one step, and starts at it. |
| `steps` | object ([Steps](#steps)) | Yes | The flow's steps, by id: each an actor's step, which names its performer, or a tool's. Every step is reached from start by following its exits. An exit may lead back to an earlier step, making a loop, but every loop needs an exit, other than failed and timeout, that leads out of it. The same actor or tool may appear in more than one step. |

#### Inputs

The flow's typed inputs, by name, each a type declaration (value.schema.json). Every input is required: troupe perform <flow> --input <name>=<value> gives each one, parsed by its type, and the performance's start records them. Absent: the flow takes no inputs.

Under each name you give: [type declaration](value-types.md#the-types).

#### Steps

The flow's steps, by id: each an actor's step, which names its performer, or a tool's. Every step is reached from start by following its exits. An exit may lead back to an earlier step, making a loop, but every loop needs an exit, other than failed and timeout, that leads out of it. The same actor or tool may appear in more than one step.

Under each name you give: object ([Actor step](#actor-step)) or object ([Ask step](#ask-step)) or object ([Wait-for step](#wait-for-step)) or object ([Tool step](#tool-step)).

#### Actor step

A step an actor performs, in its own worktree, built on the work before it.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `performer` | string | Yes | Who does this step: an actor, by its name in config, or a role. A role one agent holds and no person does runs that agent. A role no agent holds makes it a person's step, which whoever holds the role does, or anyone when no people are configured. Config refuses a role two agents hold, one an agent and a person both hold, and one nobody holds while people are configured. |
| `direction` | string | No | What this step is asked to do, added after the performance's own direction. Absent: the step is told the performance's direction and the step before's brief only. |
| `next` | string or object ([Exits](#exits)) | No | Where the step goes when it ends: one step's id or a built-in end, for its done exit, or a map of its exits. Absent: the step ends the flow, its done exit landing the work, and its failed or timeout exit ending the performance failed or timed-out. |
| `visits` | integer | No | How many times this step may run in one performance, its visit limit: a whole number from 1. The lower of this and TROUPE_SETTING_STEP_VISITS wins, so a step can only tighten the setting. The visit past the limit doesn't run: the step whose exit routed there exits failed, with reason visit-limit. Absent: TROUPE_SETTING_STEP_VISITS, else 10. |
| `timeout` | string | No | How long this step's run may go on before it's cancelled and exits timeout: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. It wins over its actor's and the theatre's runs.timeout, and troupe perform --timeout wins over it. Absent: the actor's, else the theatre's, else the environment's, else troupe's built-in default. |
| `tools` | list of string | No | The tools this step's run is offered to call mid-step, by the same rules as an actor's tools. Present: exactly these, whatever the actor lists, so [] offers none. Absent: the actor's tools. |
| `runs` | object ([Run limits](#run-limits)) | No | The other limits this step's run is held to: these win over its actor's runs and the theatre's. Its run timeout is the step's timeout, so runs.timeout isn't set here. Absent: the actor's, else the theatre's, else the environment's, else troupe's built-in defaults. |

#### Exits

A step's exits, by name, each routed to a step's id or a built-in end.

Under each name you give: string.

#### Ask step

A step that asks a role a question and waits for its answer, which the next step is told. It changes no files, and passes the work before it on unchanged.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `tool` | `"ask"` | Yes | ask. |
| `next` | string or object ([Exits](#exits)) | No | Where this step goes once answered. A map naming exits other than failed and timeout makes the question's choices its exits: its answer is then a choice of one option, with no other, whose labels are exactly those exits, or yes-no, whose exits are yes and no. |
| `visits` | integer | No | How many times this step may run in one performance, its visit limit: a whole number from 1. The lower of this and TROUPE_SETTING_STEP_VISITS wins, so a step can only tighten the setting. The visit past the limit doesn't run: the step whose exit routed there exits failed, with reason visit-limit. Absent: TROUPE_SETTING_STEP_VISITS, else 10. |
| `timeout` | string | No | How long the question waits for an answer before troupe resume takes the step's timeout exit: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit whatever the theatre sets. An agent's call can't set it. Absent: the theatre's questions.timeout, else no limit. |
| `with` | object ([A question as asked](#a-question-as-asked)) | No | The question: its headline and answer type, a synopsis, detail or both, and optionally a recommendation and the role it's for. Checked whole when the flow is set. Absent: refused, as a question needs at least its headline and answer. |

#### A question as asked

A question as a flow's ask step writes it in with. It needs a synopsis, detail or both, as well as its headline.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `headline` | string | Yes | The question in one line, up to 120 characters, with no control character and no surrounding whitespace, such as "Keep the v1 flag or drop it?". |
| `synopsis` | string | No | What the person answering needs to know. Absent: detail says it. |
| `detail` | list of object ([Text](#text)) or object ([URL](#url)) or object ([Path](#path)) or object ([Troupe reference](#troupe-reference)) | No | Items that support the question. Absent: synopsis says it. |
| `answer` | [type declaration](value-types.md#the-types) | Yes | What an answer is: one of the nine types, with its options, bounds and consequences. |
| `recommendation` | object ([Recommendation](#recommendation)) | No | The answer recommended, and why. Absent: none is given. |
| `to` | string | No | The role it's for. Absent: the theatre's questions.to, else director. |

#### Text



| Field | Holds | Always there | What it is |
|---|---|---|---|
| `text` | string | Yes | Text that isn't blank. |

#### URL



| Field | Holds | Always there | What it is |
|---|---|---|---|
| `url` | string | Yes | An absolute http or https URL, with no whitespace. |

#### Path



| Field | Holds | Always there | What it is |
|---|---|---|---|
| `path` | string | Yes | A path in the worktree, relative, with / separators, no empty, . or .. part, and no control character. |

#### Troupe reference



| Field | Holds | Always there | What it is |
|---|---|---|---|
| `ref` | one of `"performance"`, `"diff"` | Yes | What a troupe reference names, of the asking performance: performance (shown as troupe status <performance>) or diff, its work so far (troupe diff <performance>). |

#### Recommendation

The answer recommended, as it would be given, and why. It must itself be a valid answer.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `answer` | string or number or list of [type declaration](value-types.md#the-types) or object | Yes | A value as a person would give it: a string for every type (an option's label for a choice), a number for a number, a list of labels for a choice with several, or other with free text for a choice that allows it. |
| `rationale` | string | Yes | Why the recommendation: text that isn't blank. |

#### Wait-for step

A step that waits for a pull request to reach a transition outside troupe, checked when the step starts and once on each troupe resume, whose output the next step is told. It changes no files, and passes the work before it on unchanged. Its declaration (protocol/schemas/tool/) says what it takes in with.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `tool` | `"wait-for"` | Yes | wait-for. |
| `next` | string or object ([Tool exits](#tool-exits)) | No | Where the step goes when it ends: one step's id or a built-in end, for its done exit, or a map of its exits. Absent: the step ends the flow, its done exit landing the work, and its failed or timeout exit ending the performance failed or timed-out. |
| `visits` | integer | No | How many times this step may run in one performance, its visit limit: a whole number from 1. The lower of this and TROUPE_SETTING_STEP_VISITS wins, so a step can only tighten the setting. The visit past the limit doesn't run: the step whose exit routed there exits failed, with reason visit-limit. Absent: TROUPE_SETTING_STEP_VISITS, else 10. |
| `timeout` | string | No | How long the step waits for the transition before troupe resume takes its timeout exit: a duration such as 90s, 10m, 1h30m or 2d, longer than zero, or never for no limit. Absent: no limit. |
| `with` | object ([Wait-for step's with](#wait-for-steps-with)) | No | The tool's inputs, by name, each as written (a string such as 10m, or a number) or a reference that takes a whole value: {input: <name>} for one of the flow's inputs, or {step: <id>, output: <name>} for an earlier tool step's output. Checked against the tool's declaration when the flow is set. Absent: the tool is given no inputs. |

#### Tool exits

A tool step's exits, done, failed and timeout, each routed to a step's id or a built-in end.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `done` | string | No | Where the step goes when it does what it asks. Absent: the step's done exit lands the work. |
| `failed` | string | No | Where the step goes when it fails. Absent: the performance ends failed. |
| `timeout` | string | No | Where the step goes when its deadline passes. Absent: the performance ends timed-out. |

#### Wait-for step's with

The tool's inputs, by name, each as written (a string such as 10m, or a number) or a reference that takes a whole value: {input: <name>} for one of the flow's inputs, or {step: <id>, output: <name>} for an earlier tool step's output. Checked against the tool's declaration when the flow is set. Absent: the tool is given no inputs.

Under each name you give: string or number or object ([Input reference](#input-reference)) or object ([Step reference](#step-reference)).

#### Input reference

The whole value of one of the flow's inputs, as the performance's start recorded it.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `input` | string | Yes | The flow input's name. |

#### Step reference

The whole value of one output of an earlier step, a tool's or one its actor declares, as its run's end recorded it.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `step` | string | Yes | The id of a step before this one on the path from start. |
| `output` | string | Yes | The output's name, as the step's tool or actor declares it. |

#### Tool step

A step troupe runs itself, other than ask and wait-for, with no runner or worktree: it changes no files, and passes the work before it on unchanged. Its tool's declaration (protocol/schemas/tool/) says what it takes in with.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `tool` | string | Yes | The tool this step runs: wait or wait-until (ask and wait-for have their own steps). |
| `next` | string or object ([Tool exits](#tool-exits)) | No | Where the step goes when it ends: one step's id or a built-in end, for its done exit, or a map of its exits. Absent: the step ends the flow, its done exit landing the work, and its failed or timeout exit ending the performance failed or timed-out. |
| `visits` | integer | No | How many times this step may run in one performance, its visit limit: a whole number from 1. The lower of this and TROUPE_SETTING_STEP_VISITS wins, so a step can only tighten the setting. The visit past the limit doesn't run: the step whose exit routed there exits failed, with reason visit-limit. Absent: TROUPE_SETTING_STEP_VISITS, else 10. |
| `with` | object ([Tool step's with](#tool-steps-with)) | No | The tool's inputs, by name, each as written (a string such as 10m, or a number) or a reference that takes a whole value: {input: <name>} for one of the flow's inputs, or {step: <id>, output: <name>} for an earlier tool step's output. Checked against the tool's declaration when the flow is set. Absent: the tool is given no inputs. |

#### Tool step's with

The tool's inputs, by name, each as written (a string such as 10m, or a number) or a reference that takes a whole value: {input: <name>} for one of the flow's inputs, or {step: <id>, output: <name>} for an earlier tool step's output. Checked against the tool's declaration when the flow is set. Absent: the tool is given no inputs.

Under each name you give: string or number or object ([Input reference](#input-reference)) or object ([Step reference](#step-reference)).

### Person

One person's config file, .troupe/people/<handle>.yaml: someone who works in this theatre, the emails that are them, and the roles they hold. The file's name is the person's handle, their name in config: lowercase letters, digits and -, starting with a letter, at most 64. troupe never matches who is acting against the handle, only against the emails. Every email listed is visible to anyone who can read the repository. troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. |
| `emails` | list of string | No | The emails that are this person, such as their git user.email or a host's no-reply address (123+sam@users.noreply.github.com). Only an email identifies a person, so a bare name such as an OS login is refused. Compared case-insensitively, and each email belongs to one person. A person with no emails can't be matched to anyone acting. |
| `roles` | list of string | No | The roles this person holds, each a declared role: director, or one under roles. Each role is listed once. Roles are advisory: they say whom to ask, not who may answer. |

### Role

One role's config file, .troupe/roles/<name>.yaml: a job in this theatre's process, such as qa, which questions, and the steps a flow gives a role, can be addressed to. The file's name is the role's name: lowercase letters, digits and -, starting with a letter, at most 64. Actors, roles and flows share one set of names, and troupe (troupe itself, as its landing check's role), discard and stop are reserved. director is built in and always declared; its file holds only an override of its built-in description. A role says what it's for and nothing about who may hold it. troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. |
| `description` | string | Yes | What the role is for in this theatre, for the people and agents deciding whom to ask, such as "Checks behaviour before release". Required, and not blank. For director, it overrides the built-in description; unset, the built-in applies. |

### Runtime

One runtime's config file, .troupe/runtimes/<name>.yaml: a service a runner talks to. The file's name is the runtime's name. It holds only what the theatre's config sets: a built-in runtime's other fields are troupe's defaults, and the person's environment overrides any of them (TROUPE_RUNTIME_<NAME>_ENDPOINT, _MODEL, _CREDENTIAL_ENV, _ENGINE). troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. |
| `endpoint` | string | No | The base URL the runner's API is served under: http or https, a host and an optional port and path, with no user info, query or fragment. The runner adds its own paths. Required for a runtime that isn't built in, and refused for an in-process built-in (mistralrs), which loads its model in the runner's own process. |
| `model` | string | No | The model a run uses when its actor sets none, as the service names it. |
| `credential` | object ([Runtime's credential](#runtimes-credential)) | No | Where the runtime's credential comes from. Never the credential itself: config is committed, so it holds only a reference. |
| `engine` | one of `"claude"`, `"lm-studio"`, `"ollama"`, `"llama.cpp"` | No | What serves the endpoint: claude, lm-studio, ollama or llama.cpp. A runner that needs the service's quirks reads it, such as the anthropic runner, which counts LM Studio's cached input differently from Claude's API and Ollama; others ignore it. The built-in anthropic runtime's is claude and ollama's is ollama. Leave it unset when none fits: a runner then assumes nothing about the service. |
| `prices` | object ([Prices](#prices)) | No | What each model costs at this service, by the model's name exactly as a run names it, in US dollars per million tokens. A runner whose service reports no cost estimates one from the run's model's price, marked as an estimate; a model with no price gets none. Set a rate for every kind of token the service's runs use, cacheRead and cacheWrite included (0 for a kind it doesn't charge for), or runs that use it get no estimate. In a config set path, a model's name that holds a dot goes in brackets: runtimes.openai.prices[gpt-4.1]. |

#### Runtime's credential

Where the runtime's credential comes from. Never the credential itself: config is committed, so it holds only a reference.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `env` | string | Yes | The name of the environment variable that holds the credential, read from the person's environment when a run starts. It can't be one of troupe's own (TROUPE_...). |

#### Prices

What each model costs at this service, by the model's name exactly as a run names it, in US dollars per million tokens. A runner whose service reports no cost estimates one from the run's model's price, marked as an estimate; a model with no price gets none. Set a rate for every kind of token the service's runs use, cacheRead and cacheWrite included (0 for a kind it doesn't charge for), or runs that use it get no estimate. In a config set path, a model's name that holds a dot goes in brackets: runtimes.openai.prices[gpt-4.1].

Under each name you give: object ([Price](#price)).

#### Price

What a model costs at a service, in US dollars per million tokens of each kind, named after the result's usage counters. A rate a price doesn't give is unknown, not zero: an estimate needs a rate for every kind of token the run used.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `input` | number | Yes | US dollars per million input tokens, cache reads and writes excluded. |
| `output` | number | Yes | US dollars per million output tokens. |
| `cacheRead` | number | No | US dollars per million input tokens read from the service's prompt cache. |
| `cacheWrite` | number | No | US dollars per million input tokens written to the service's prompt cache. |

### Source

One signal source's config file, .troupe/sources/<name>.yaml: the outside system a source plugin watches, such as GitHub. The file's name is the source's name, which must be one troupe knows (github). It holds only what the theatre's config sets: the built-in source's other fields are troupe's defaults, and the person's environment overrides any of them (TROUPE_SOURCE_<NAME>_ENDPOINT, _CREDENTIAL_ENV, _CREDENTIAL_LOGIN). troupe writes this file from the theatre's config events, and every field is set with troupe config set.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. |
| `endpoint` | string | No | The base URL of the system's API: http or https, a host and an optional port and path, with no user info, query or fragment. The built-in github source's is https://api.github.com; GitHub Enterprise's is https://<host>/api/v3. |
| `credential` | object ([Source's credential](#sources-credential)) | No | Where the source's credential comes from. Never the credential itself: config is committed, so it holds only references. troupe reads it when it checks the source, and never writes its value anywhere. |

#### Source's credential

Where the source's credential comes from. Never the credential itself: config is committed, so it holds only references. troupe reads it when it checks the source, and never writes its value anywhere.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `env` | string | No | The name of the environment variable that holds the credential, read first. It can't be one of troupe's own (TROUPE_...). Absent: the built-in's, GITHUB_TOKEN for github. |
| `login` | one of `"gh"` | No | A tool whose login gives the credential when the variable isn't set: gh, whose token for the endpoint's host troupe asks for with gh auth token (github.com for api.github.com). Absent: the built-in's, gh for github. |

### Theatre

The theatre's settings file, .troupe/theatre.yaml: settings that apply across the whole theatre. Where a step or an actor can also set one, the theatre's value is the default they override, and troupe's built-in default applies when none of them sets it. troupe writes this file from the theatre's config events when the theatre has any setting, and every field is set with troupe config set theatre.<field>.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `$schema` | string | No | Where this file's schema is, so editors can check it. troupe writes it. Absent: editors can't find the schema. |
| `questions` | object ([Theatre's questions](#theatres-questions)) | No | How the theatre's questions are asked. Absent: each question's own settings, else troupe's built-in defaults. |
| `env` | list of string or object ([Passed variable](#passed-variable)) | No | The environment variables every actor's runs pass to their runner and its tools, by name, when the actor's own env doesn't say: for example GITHUB_TOKEN. Names only, never values. An item may be {name, mask: false} to pass a value that isn't secret unmasked. An actor's env wins whole over this list. Absent: TROUPE_SETTING_RUNNER_ENV, else none. |
| `waitFor` | object ([Theatre's wait for](#theatres-wait-for)) | No | How long a wait-for waits for its pull request transition when its step, or an agent's actor, doesn't say, before troupe resume fails it. Absent: no limit. |
| `runs` | object ([Run limits](#run-limits)) | No | The limits every actor's runs are held to when the actor, or its flow step, doesn't say: an actor's or a step's runs, and troupe perform --timeout, win over these, and these win over the environment's TROUPE_SETTING_RUN_ variables. Absent: the environment's, else troupe's built-in defaults. |

#### Theatre's questions

How the theatre's questions are asked. Absent: each question's own settings, else troupe's built-in defaults.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `to` | string | No | The role a question goes to when its step, or an agent's ask call and its actor, don't name one: a role the theatre declares, whether or not anyone holds it. Absent: director, troupe's built-in default. |
| `timeout` | string | No | How long a question waits for an answer when its step, or an agent's actor, doesn't say, before troupe resume takes an ask step's timeout exit, or does what onTimeout says for an agent's question: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. A step's or an actor's own timeout wins, never included. Absent: no limit. |
| `onTimeout` | one of `"recommendation"`, `"fail"` | No | What troupe resume does once an agent's mid-step question's deadline has passed unanswered, when its actor doesn't say. recommendation: troupe takes the question's recommendation as the answer, which an agent's question always has; fail: the step fails. An ask step's deadline takes its timeout exit instead. Absent: fail. |

#### Theatre's wait for

How long a wait-for waits for its pull request transition when its step, or an agent's actor, doesn't say, before troupe resume fails it. Absent: no limit.

| Field | Holds | Always there | What it is |
|---|---|---|---|
| `timeout` | string | No | How long a wait-for waits when its step, or an agent's actor, doesn't say, before troupe resume takes a wait-for step's timeout exit, or fails an agent's call's step: a duration such as 90s, 10m, 1h30m or 2d, longer than zero. A step's or an actor's own timeout wins, never included. Absent: no limit. |
| `onTimeout` | one of `"fail"` | No | What troupe resume does once an agent's wait-for call's deadline has passed and its transition hasn't been seen, when its actor doesn't say; a wait-for step's deadline takes its timeout exit instead. fail: the step fails, and the performance with it; a wait-for has no recommendation to take. Absent: fail. |
<!-- end generated: config -->
