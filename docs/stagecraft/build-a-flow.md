---
title: Build a flow
description: Designing how work moves.
status: written
prerelease: true
---

A flow runs several actors one after another, as one [performance](../the-company/performances-and-runs.md). Each
step builds on the work of the steps before it. This page shows how to write one. [Flows](../the-company/flows.md)
says how they work, and [Walk a flow through every cue](walk-through-every-cue.md) performs one from start to
finish.

## Write a flow

A flow is part of your config, like an actor. Each flow has its own file, `.troupe/flows/<name>.yaml`, holding its
steps in the order they run:

```yaml
steps:
  - actor: writer
  - actor: reviewer
    direction: Review what the writer changed, and fix what's wrong.
  - actor: tester
```

Or set it with `troupe config set`:

```sh
troupe config set 'flows.review.steps=[{"actor": "writer"}, {"actor": "reviewer", "direction": "Review what the writer changed."}, {"actor": "tester"}]'
```

Each step has:

| Field | Required | What it is |
|---|---|---|
| `actor` | Yes | The actor the step runs, by its name in your config |
| `id` | No | A name for the step, so a later step can [name its output](#inputs-and-references) |
| `direction` | No | What this step is asked to do, on top of the direction you give the whole flow |
| `approvers` | No | Who may let this step's work through, written as an actor's [approvers](../the-company/gates-and-decisions.md) are. Without it, the step uses its actor's approvers, or troupe's default |
| `tools` | No | The tools this step's agent may call mid-step to pause its run, such as `[wait]`. Without it, the step uses its actor's `tools`; `[]` offers none. See [Let an actor wait mid-step](#let-an-actor-wait-mid-step) |

## Wait between steps

A step can run a [tool](../the-company/flows.md#tool-steps) instead of an actor, with its inputs under `with`.
`wait` waits for a duration, written in days, hours, minutes and seconds, in that order, each with its unit (`90m`,
`1h30m`, `2d`):

```yaml
steps:
  - actor: writer
  - tool: wait
    with:
      for: 1h
  - actor: reviewer
```

A tool step has:

| Field | Required | What it is |
|---|---|---|
| `tool` | Yes | The tool the step runs: `wait`, `wait-until`, `ask` or `wait-for` |
| `id` | No | A name for the step, so a later step can [name its output](#inputs-and-references) |
| `with` | Depends | The tool's inputs. `wait` needs `for`, the duration to wait. `wait-until` needs `until`, and takes `zone`. Each is written out, or [a reference](#inputs-and-references). `ask` needs `headline` and `answer`, and a `synopsis` or `detail`, all written out. `wait-for` needs `source`, `pr` and `transition`, and takes `repo` |

`troupe perform review` stops at the wait with exit 4 until it's due; then `troupe resume <performance>` carries it
on. A wait of `0s` doesn't pause.

## Wait until a time

`wait-until` waits until a time of day or a timestamp:

```yaml
steps:
  - actor: writer
  - tool: wait-until
    with:
      until: "09:00"
  - actor: reviewer
```

- **A time of day** (`09:00`, or `09:00:30`) means its next occurrence: today's when it's still to come, else
  tomorrow's. Started at 10:00, `until: "09:00"` waits until 09:00 tomorrow. Started at 09:00 exactly, it doesn't
  pause.
- **A timestamp** (`2026-12-12T09:00`, or with an offset, `2026-12-12T09:00+11:00`) waits until that instant. One
  already past doesn't pause, and the next step is told it was already due.
- **The zone.** A time of day, or a timestamp without an offset, is read in the zone of the machine that runs the
  step, unless the step names one with `zone`, such as `zone: Europe/London`. The machine's zone is `TZ` when it's
  set (an IANA zone name, such as `Australia/Sydney`), else the one your system is set to. If troupe can't name it,
  it refuses the step and says to give it a `zone` or set `TZ`. A timestamp with an offset can't have a
  `zone` too, since the offset already says when it is. A time the clocks skip that day is due once they've gone
  forward (02:30 becomes 03:30), and a time that happens twice is due the first time.

When the step starts, troupe works out the instant it's due and records it, so it holds whichever machine resumes the
flow. `troupe status` shows `step 2/3 wait-until: waiting until 2026-12-07 09:00`, with the date when it isn't today.

Quote the time in YAML: `"09:00"`. YAML reads an unquoted timestamp with seconds, such as `2026-12-12T09:00:00Z`, as
a date rather than as the text you wrote, and troupe refuses it, saying to quote it.

## Let an actor wait mid-step

A wait step waits between steps. An agent can also wait in the middle of its own step, when it's the one that knows
it has to: a tester that has started a slow build, say. Give its actor `tools` (see
[Roles and actors](../the-company/roles-and-actors.md#actors-today)), or give one step its own list:

```yaml
steps:
  - actor: writer
    tools: [wait]
  - actor: tester
    tools: []
```

A step's `tools` replaces its actor's list for that step: here `writer` may wait whatever it lists, and `tester` may
not, whatever it lists. Without `tools`, a step uses its actor's. A tool step takes no `tools`, and runs whatever
tools any actor lists.

When the agent calls `wait`, its run pauses and the flow waits with it: `troupe perform` stops with exit 4, and
`troupe status` shows `step 1/2 writer called wait: waiting until 14:32`. `troupe resume <performance>` carries the
same run on once it's due, with its conversation, and the step ends as it would have without the pause, at its gate
and then the next step. `--now --reason TEXT` cuts the wait short, and `troupe discard <performance>` ends the flow.

A step's `tools: [ask]` lets its agent ask a question mid-step instead: its run pauses until someone runs `troupe
answer <performance>`, and then carries on with the answer. [Escalation](../the-company/escalation.md#an-agent-asking-mid-step)
says how.

A step's `tools: [wait-for]` lets its agent wait for a pull request mid-step, as a
[wait-for step](#wait-for-a-pull-request) does: once troupe sees it happen, the agent carries on with what troupe saw.
A pull request that isn't there, or a source troupe doesn't know, is an error the agent is told and goes on from.

Only a runner that can carry a conversation on can pause. Every runner troupe ships can; on one that can't,
`troupe perform` refuses a flow whose step offers tools to its actor, before anything is recorded
(`actor.cannot-pause`). Set that step's `tools: []` to run the actor without them.

## Inputs and references

A flow can take inputs, given each time it's performed. Declare each under `inputs` with its type (`text`,
`number`, `duration`, `date`, `time`, `datetime`, `zone`, `yes-no` or `choice`, each with the fields
[Value types](../prompt-book/value-types.md) lists), and a tool step can take its input
from one, or from an earlier step's output, by naming it instead of writing a value. In
`.troupe/flows/pause-twice.yaml`:

```yaml
inputs:
  delay:
    type: duration
steps:
  - id: first
    tool: wait
    with:
      for: {input: delay}
  - tool: wait
    with:
      for: {step: first, output: for}
```

```sh
troupe perform pause-twice --input delay=0s
```

- **`{input: <name>}`** is the flow's input of that name, as `--input` gave it.
- **`{step: <id>, output: <name>}`** is the named output of the earlier step with that `id`, as its run recorded it.
  A tool's outputs are [listed below](#every-tools-inputs-and-outputs). An actor's step's outputs are the ones its actor declares ([below](#an-actors-outputs)).

A reference is a whole value: it can't sit inside text. troupe resolves it when its step starts, so a step-output
reference after a pause takes what the step recorded, and the step's run records the value it got.
`troupe perform <flow> --rehearse` shows an input reference as its value and a step-output reference as what it
names (`for from step first's for`).

Every input is required. `troupe perform` refuses a missing input, one the flow doesn't declare, and a value its
type refuses, before anything is recorded, naming the input and its type. A value that breaks the bound of the input
it fills is refused the same way, naming the step. A step's output that does is caught when that step starts: the
step ends `could-not-start` with `run.reference-refused`, and the flow stops there.

Each step can also read every step before it, whatever its kind, from its worktree:

- **`.troupe/performance/<n>-<name>/step.json`**: the step's number, its `id` when it has one, its kind (`actor` or
  `tool`), the actor or tool it ran, its inputs and outputs as typed values (an ask's answer as JSON of its shape),
  and its status: its outcome and, for an actor's step, what was done with its changes. Its shape is
  [`step.schema.json`](https://github.com/troupe-run/troupe/blob/main/protocol/schemas/performance/step.schema.json).
  Beside it, `output.json` holds a tool's output, or the outputs of an actor that declares them.
- **`.troupe/performance/inputs.json`**: the performance's inputs as typed values, in every step's worktree from the
  first, when the flow has any.

Each step's direction also lists the inputs, one line each, after the flow's direction. These files are never part
of a diff. An agent reads the same with the `Steps` tool: every earlier step in a few lines each, or one in full.

### An actor's outputs

An actor that [declares outputs](../the-company/roles-and-actors.md#actors-today) hands them on: its agent sets each
with the `Output` tool, and its run's end records them. Each output is a type declaration
([Value types](../prompt-book/value-types.md#output-declaration)). A later tool step can name one, as it names a
tool's. With
`deployer` declaring `settle`, a duration, set to how long its change needs before it's checked, in
`.troupe/flows/deploy-and-check.yaml`:

```yaml
steps:
  - id: deploy
    actor: deployer
  - tool: wait
    with:
      for: {step: deploy, output: settle}
  - actor: checker
```

troupe checks the reference when the flow is set: `deployer` must declare `settle`, and a duration must fit `for`.
It resolves it when the step starts, from what `deployer`'s run recorded. An optional output the run didn't set ends
the step `could-not-start` with `run.reference-refused`, naming the reference, and the flow stops there. The next
step's brief lists the outputs too, such as `Outputs: settle: 10m`.

## Ask a question

`ask` asks a role a [question](../the-company/escalation.md), and the flow waits for its answer:

```yaml
steps:
  - actor: writer
  - tool: ask
    with:
      headline: Ship the writer's change to reviewers?
      synopsis: writer changed the CLI's flags.
      detail:
        - ref: diff
        - path: src/cli.py
      answer:
        type: yes-no
        consequences:
          yes: reviewer is told to ship it
          no: reviewer is told to hold it back
      recommendation:
        answer: yes
        rationale: the tests pass
  - actor: reviewer
```

| Input | Required | What it is |
|---|---|---|
| `headline` | Yes | The question in one line, up to 120 characters |
| `synopsis` | One of the two | What the person answering needs to know |
| `detail` | One of the two | Items that support it, in order: `text`, a `url`, a `path` in the work, or `ref: diff` (the flow's work so far) or `ref: performance` (its status) |
| `answer` | Yes | What an answer is: a type, such as `yes-no`, `choice`, `number`, `date`, `time`, `datetime`, `duration`, `zone` or `text`, with its own fields, such as a choice's `options`, each a `label` with an optional `consequence` |
| `recommendation` | No | The answer recommended, written as it would be given, and its `rationale` |
| `to` | No | The role it's for. Without it, the theatre's `questions.to`, else `director` |

[Value types](../prompt-book/value-types.md) lists every answer type and its fields. A recommendation must itself
be a valid answer, checked when you set the flow and again when the question is asked.

`troupe perform review` stops at the ask with exit 4, and `troupe answer <performance> yes --reason "looks fine"`
carries it on. The flow's steps run whatever the answer: the next step is told it, and acts on it as its
instructions say. To send every question in the theatre to one role, set it once:

```sh
troupe config set theatre.questions.to=director
```

The theatre's settings are in `.troupe/theatre.yaml`. A step's `to` overrides it.

A later tool step can [name](#inputs-and-references) an ask's `reason`, `by` or `role`, each text. Its
`answer` is JSON of the question's answer type rather than a typed value, so naming it is refused.

### Give a question a time limit

A question waits for its answer for as long as it takes. To let an unattended flow carry on, or stop cleanly, set a
time limit on the step, beside `tool:` rather than in `with`, because `with` is the question itself:

```yaml
  - tool: ask
    timeout: 2d
    onTimeout: recommendation
    with:
      headline: Ship the writer's change to reviewers?
      ...
```

| Setting | What it is |
|---|---|
| `timeout` | How long the question waits, as a duration such as `90m` or `2d`, or `never` for no limit even when the theatre sets one |
| `onTimeout` | What `troupe resume` does after the deadline: `recommendation` takes the recommendation as the answer, `fail` fails the step. Without one, `fail` |

To give every question in the theatre a limit, set it once. A step's own settings override it, each on its own:

```sh
troupe config set theatre.questions.timeout=1d theatre.questions.onTimeout=fail
```

A limit that would take a recommendation the question doesn't have is refused, whether you set the flow or the
theatre. [Escalation](../the-company/escalation.md#when-nobody-answers-in-time) says what resume does at and after
the deadline.

## Wait for a pull request

`wait-for` waits for something to happen to a pull request outside troupe: opened, ready for review, blocked, merged
or closed. Here the writer opens a pull request and says its number with an [output](#an-actors-outputs), and the flow
waits for someone to merge it before the reviewer starts:

```yaml
steps:
  - actor: writer
    id: write
  - tool: wait-for
    with:
      source: github
      pr: { step: write, output: pr }
      transition: merged
  - actor: reviewer
```

| Input | Required | What it is |
|---|---|---|
| `source` | Yes | The [source](sources.md) to ask: `github` |
| `pr` | Yes | The pull request's number, written out or [a reference](#inputs-and-references) to an earlier step's output |
| `transition` | Yes | What to wait for: `opened`, `ready` (out of draft), `blocked` (it can't merge now: a conflict, a failing required check or a missing review), `merged`, or `closed` (closed without merging) |
| `repo` | No | The repository, as `owner/name`. Without it, the theatre's `origin` remote |

troupe asks the source when the step starts. If it has already happened, the step ends at once. If not,
`troupe perform` stops with exit 4, and `troupe status` shows the last check, without asking the source again:

```text
3f2a9c1e  release  step 2/3 wait-for: waiting for PR #12 to merge (open, checked 10:42)
```

troupe doesn't watch the pull request. Each `troupe resume <performance>` asks the source once: if it has happened,
the flow carries on; if not, resume is refused, saying what it saw (`still waiting for PR #12 to merge (open, checked
10:42 UTC)`), and you try again later. `--now` is refused: a wait-for carries on only once troupe sees it happen, so
run `troupe resume` without it. To stop waiting, `troupe discard <performance>`. If the source can't answer (GitHub is down, or the token is wrong), resume says so and
the flow keeps waiting.

Each answer is recorded as an event by the source's system actor, such as `github@build-01`, so `troupe logs` shows
every check. The next step's brief says what troupe saw, such as `PR #12 merged by ada at 10:31 UTC on 2026-12-05`,
and a later step can [name](#inputs-and-references) its outputs: `pr`, `repo`, `transition`, `at`, `by` (who did it,
when the source names them) and `reasons` (why it's blocked).

A pull request that isn't there fails the step, and the flow with it. The source needs its credential: for GitHub,
`GITHUB_TOKEN` (see [Sources](sources.md)).

### Give a wait a time limit

A wait-for waits as long as it takes. Give it a limit beside `tool:`, as a question's is, and the step fails once
it has passed and troupe still hasn't seen it happen:

```yaml
  - tool: wait-for
    timeout: 2d
    with:
      source: github
      pr: 12
      transition: merged
```

`onTimeout` takes only `fail`: a wait-for has no recommendation to take. A resume after the deadline still asks the
source, and if it has happened by then, the flow carries on. To give every wait in the theatre a limit, set
`waitFor`, which a question's settings don't touch; an actor's `waitFor` limits the waits its agent starts mid-step,
and a step's or an actor's `timeout: never` means no limit, whatever the theatre sets:

```sh
troupe config set theatre.waitFor.timeout=1d
troupe config set actors.writer.waitFor.timeout=2h
```

## Every tool's inputs and outputs

Each tool's inputs, the outputs it hands on, and what an agent gives it mid-step, from the tool's own declaration.
For an output, Required says whether the tool always sets it.

<!-- generated: tools (from the tools' declarations; regenerate with `uv run scripts/docs_reference.py`) -->
### `wait`

Wait for a length of time, then carry on. The performance pauses until it's due, and troupe resume carries it on.

Its inputs, in a tool step's `with`:

| Name | Holds | Required | What it is |
|---|---|---|---|
| `for` | duration | Yes | How long to wait, such as 90s, 10m, 1h30m or 2d. |

Its outputs, which a later step can [name](#inputs-and-references):

| Name | Holds | Required | What it is |
|---|---|---|---|
| `for` | duration | Yes | How long it was asked to wait. |
| `due` | datetime | Yes | When it was due: the instant its run started plus for. |
| `resumed` | datetime | Yes | When it carried on. |
| `early` | yes-no | Yes | yes when someone cut it short with troupe resume --now, no otherwise. |

What an agent gives it when it calls it mid-step:

| Name | Holds | Required | What it is |
|---|---|---|---|
| `for` | duration | Yes | How long to wait, such as 90s, 10m, 1h30m or 2d. |

### `wait-until`

Wait until a time of day or a timestamp, then carry on. The performance pauses until it's due, and troupe resume carries it on.

Its inputs, in a tool step's `with`:

| Name | Holds | Required | What it is |
|---|---|---|---|
| `until` | time or datetime | Yes | When to carry on: a time of day such as 09:00, whose next occurrence it waits for, or a timestamp such as 2026-12-12T09:00 or 2026-12-12T09:00+11:00. A timestamp already past carries on straight away. |
| `zone` | zone | No | The zone a time of day, or a timestamp without an offset, is read in, such as Europe/London. Without it, the zone of the machine that runs the step. |

Its outputs, which a later step can [name](#inputs-and-references):

| Name | Holds | Required | What it is |
|---|---|---|---|
| `until` | time or datetime | Yes | When it was asked to carry on, as given: a time of day with the zone it was read in, or a timestamp. |
| `due` | datetime | Yes | When it was due: the instant until named when its run started. |
| `resumed` | datetime | Yes | When it carried on. |
| `early` | yes-no | Yes | yes when someone cut it short with troupe resume --now, no otherwise. |

What an agent gives it when it calls it mid-step:

| Name | Holds | Required | What it is |
|---|---|---|---|
| `until` | datetime | Yes | When to carry on: a timestamp with an offset, such as 2026-12-12T09:00+11:00. A timestamp already past carries on straight away. |

### `ask`

Ask a role a question, then carry on with its answer. The performance waits until someone answers it with troupe answer.

Its inputs, in a tool step's `with`:

| Name | Holds | Required | What it is |
|---|---|---|---|
| `headline` | JSON: the question schema's `headline` | Yes | The question in one line, up to 120 characters. |
| `synopsis` | JSON: the question schema's `synopsis` | No | What the person answering needs to know. A question has a synopsis, detail or both. |
| `detail` | JSON: the question schema's `detail` | No | Items that support the question: text, or links to a URL, a path in the worktree or a troupe reference (performance or diff). |
| `answer` | JSON: the value schema's `declaration` | Yes | What an answer is: one of the eight types, such as {type: yes-no}. |
| `recommendation` | JSON: the question schema's `recommendation` | No | The answer recommended, which must itself be a valid answer, and its rationale. |
| `to` | JSON: the question schema's `role` | No | The role the question is for: one the theatre declares in config, such as director, whether or not anyone holds it. Absent: the theatre's questions.to, else director. |

Its outputs, which a later step can [name](#inputs-and-references):

| Name | Holds | Required | What it is |
|---|---|---|---|
| `answer` | JSON: the value schema's `value` | Yes | The answer, as a typed value of the question's type. |
| `reason` | text | Yes | Why, in the words of whoever answered. |
| `by` | text | Yes | Who answered, by their identity's id, such as human:ada. |
| `role` | text | Yes | The role they answered in. |

What an agent gives it when it calls it mid-step:

| Name | Holds | Required | What it is |
|---|---|---|---|
| `headline` | JSON: the question schema's `headline` | Yes | Your question in one line, up to 120 characters, such as "Keep the v1 flag or drop it?". |
| `synopsis` | JSON: the question schema's `synopsis` | No | What the person answering needs to know to decide, in a few sentences. Give a synopsis, detail or both. |
| `detail` | JSON: the question schema's `detail` | No | Items that support the question: text, or links to a URL, a path in the worktree or a troupe reference (performance or diff). |
| `answer` | JSON: the value schema's `declaration` | Yes | What an answer is: one of the answer types, such as {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]}. |
| `recommendation` | JSON: the question schema's `recommendation` | Yes | The answer you recommend, as it would be given (an option's label for a choice), and why. It must itself be a valid answer. An agent's question always brings one. |
| `to` | JSON: the question schema's `role` | No | The role the question is for: one of the roles this tool's description lists, by its name. Absent: your actor's questions.to, else the theatre's, else director. |

### `wait-for`

Wait for a pull request to be opened, ready, blocked, merged or closed, then carry on. It's checked when it starts and each time troupe resume runs; until troupe sees it happen, the performance waits.

Its inputs, in a tool step's `with`:

| Name | Holds | Required | What it is |
|---|---|---|---|
| `source` | text | Yes | The source to ask, by name: github. |
| `pr` | whole number, at least 1 | Yes | The pull request's number, such as 12, or a reference to an earlier step's output that holds one. |
| `transition` | one of `opened`, `ready`, `blocked`, `merged`, `closed` | Yes | What to wait for: opened (it exists), ready (out of draft), blocked (it can't merge now: a conflict, a failing required check or a missing review), merged, or closed (closed without merging). |
| `repo` | text | No | The repository, as owner/name. Without it, the theatre's origin remote. |

Its outputs, which a later step can [name](#inputs-and-references):

| Name | Holds | Required | What it is |
|---|---|---|---|
| `pr` | whole number, at least 1 | Yes | The pull request's number. |
| `repo` | text | Yes | The repository, as the source named it, such as owner/name. |
| `transition` | one of `opened`, `ready`, `blocked`, `merged`, `closed` | Yes | What happened. |
| `at` | datetime | Yes | When it happened, as the source reported it; for blocked, when it was seen blocked. |
| `by` | text | No | Who did it, by the source's name for them, such as ada. Absent when the source names nobody. |
| `reasons` | one or more of `conflict`, `failing-check`, `missing-review` | No | Why it's blocked: conflict, failing-check or missing-review. Only for blocked. |

What an agent gives it when it calls it mid-step:

| Name | Holds | Required | What it is |
|---|---|---|---|
| `source` | text | Yes | The source to ask, by name: github. |
| `pr` | whole number, at least 1 | Yes | The pull request's number, such as 12. |
| `transition` | one of `opened`, `ready`, `blocked`, `merged`, `closed` | Yes | What to wait for: opened (it exists), ready (out of draft), blocked (it can't merge now: a conflict, a failing required check or a missing review), merged, or closed (closed without merging). |
| `repo` | text | No | The repository, as owner/name. Leave it out for the repository you're working in (its origin remote). |
<!-- end generated: tools -->

## Rehearse a flow

`troupe perform <flow> --rehearse` runs every check a perform makes and starts nothing: it records no event, asks
no question and asks no source. It shows each step as it would start. An actor's step shows its runner, stage,
effects, workspace and approvers. A tool's step shows its inputs and its `id`, and what it would work out as it
starts:

- an `ask`: who it would go to (`to`), and its time limit, each with where it came from;
- a `wait-for`: its time limit, the source and the endpoint troupe would ask, the repository (the step's `repo`, or
  your `origin` remote), and where its credential would come from. It never shows the credential, and never runs
  `gh` to find one. When the repository can't be named, or a source setting can't be used, it shows the notice the
  step would fail or pause with.

For a flow of an actor's step, two waits, a wait-until, an ask and a wait-for, given its input `delay`:

```text
$ troupe perform cues --input delay=5m --rehearse
would perform the flow cues, 6 steps
step 1/6: would perform writer
    ...
step 2/6: would run the tool wait (for 5m)
    id: pause
step 3/6: would run the tool wait-until (until 09:00:00 Europe/London, zone Europe/London)
step 4/6: would run the tool ask (answer yes-no, headline Ship it?, synopsis The build is done.)
    to: director (default)
    timeout: 1h (step), then fail (default)
step 5/6: would run the tool wait-for (pr 12, source github, transition merged)
    timeout: 2h (step), then fail (default)
    source: github at https://api.github.com (default)
    repository: git@github.com:acme/app.git (origin remote)
    credential: GITHUB_TOKEN (default, not set), else the gh login (default, not asked in a rehearsal)
step 6/6: would run the tool wait (for from step pause's for)
Rehearsal: nothing was started or recorded.
```

It exits 3. Anything a perform would refuse before a step starts, such as a missing input or a reference to an
output the step doesn't have, the rehearsal refuses with the same code.

## What a flow must hold

troupe refuses a flow it couldn't perform, when you set it or when it sweeps a hand edit, naming the flow, the step
and what's wrong:

- **At least one step.**
- **Each step names an actor or a tool, not both.** A tool step takes no `direction` or `approvers`.
- **Each step names an actor your config has, or a tool troupe has.** Removing an actor a flow uses is refused too,
  naming the flow.
- **A tool step's inputs are the ones it declares, each of its type.** A missing, unknown or malformed input is
  refused, naming the input and what it takes, never repeating the value. An ask's recommendation must be a valid
  answer, and its `to` a role a question can go to.
- **A flow's inputs are named as actors are, each with a type declaration troupe accepts.** An input a reference
  names can't be removed while a step names it.
- **Each step's `id` is unique in its flow.**
- **A reference names something that will be there**: an input the flow declares, or an output the tool or actor of
  an earlier step with that `id` declares.
- **A reference's type fits the input it fills.** A duration fills a duration, and a choice fills a choice whose
  labels include all of its own. Bounds are checked on the value, when the step runs.
- **Each step's actor works in its own worktree.** A flow's steps build on each other away from your files, so an
  actor that works in the theatre (`workspace: theatre`) can't be a step.
- **A flow's name isn't an actor's or a role's.** Actors, roles and flows share one set of names, the built-in
  `director` included, so `troupe perform <name>` knows which to run. `troupe`, `discard` and `stop` are reserved,
  so no flow can take them either.

The same actor can appear in more than one step: writer, reviewer, writer is a valid flow.

## Rename a flow, or its actors

`troupe config mv flows.review flows.check` renames a flow and moves its file. Renaming an actor, with
`troupe config mv actors.writer actors.author`, also renames it in every flow step that names it, in the same change.
