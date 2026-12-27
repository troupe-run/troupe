---
title: Build a flow
description: Designing how work moves.
status: written
prerelease: true
---

A flow runs several actors one after another, as one [performance](../the-company/performances-and-runs.md),
going on from each step by the exit it took. Each step builds on the work of the steps before it. This page shows how to write one. [Flows](../the-company/flows.md)
says how they work, and [Walk a flow through every cue](walk-through-every-cue.md) performs one from start to
finish.

## Write a flow

A flow is part of your config, like an actor. Each flow has its own file, `.troupe/flows/<name>.yaml`, holding its
steps as a map by id. `start` names the step it starts at, and each step's `next` names the step that runs after it:

```yaml
start: write
steps:
  write:
    performer: writer
    next: review
  review:
    performer: reviewer
    direction: Review what the writer changed, and fix what's wrong.
    next: test
  test:
    performer: tester
```

Or set it with `troupe config set`:

```sh
troupe config set 'flows.review={"start": "write", "steps": {"write": {"performer": "writer", "next": "review"}, "review": {"performer": "reviewer", "direction": "Review what the writer changed.", "next": "test"}, "test": {"performer": "tester"}}}'
```

A step's id is its key: `write`, `review` and `test` here. troupe names each step by its id wherever it shows one, and
a later step [names an earlier one's output](#inputs-and-references) by it. One step, or its field, can be set on its
own by its path, such as `troupe config set flows.review.steps.review.direction "Check the tests too."`.

A flow of one step needs no `start`: it starts at its only step. A flow of more than one must name it.

Each actor's step has:

| Field | Required | What it is |
|---|---|---|
| `performer` | Yes | Who does the step: an actor, by its name in your config, or a role one agent holds ([below](#name-a-role-not-an-agent)). A role only people hold makes it a person's step, which whoever holds the role does ([Do a step yourself](do-a-step-yourself.md)), and so does a role nobody holds while no people are configured, which anyone may do |
| `next` | No | Where the step goes when it's done: a step's id, or `land`, `discard` or `stop`. Or a map of its [exits](#how-a-step-ends-its-exit), each to a step or an end. Without it, this step ends the flow, and the work lands through troupe's [landing check](../the-company/approvals-and-decisions.md#the-landing-check) |
| `direction` | No | What this step is asked to do, on top of the direction you give the whole flow |
| `timeout` | No | How long the step's run may go on, such as `30m`. It wins over its actor's and the theatre's `runs.timeout`, and `troupe perform --timeout` wins over it. See [A run's limits](../the-company/performances-and-runs.md#a-runs-limits). A person's step has until its `timeout` from when it starts waiting, its deadline; it has no deadline without one ([Do a step yourself](do-a-step-yourself.md)) |
| `runs` | No | The step's other [run limits](../the-company/performances-and-runs.md#a-runs-limits), which win over its actor's. Its run timeout is its `timeout`, so a step's `runs.timeout` is refused |
| `tools` | No | The tools this step's agent may call mid-step to pause its run, such as `[wait]`. Without it, the step uses its actor's `tools`; `[]` offers none. See [Let an actor wait mid-step](#let-an-actor-wait-mid-step) |

Nothing waits between steps, and neither a step nor an actor has approvers. To see the work before it goes on, or
before it lands, add a step that approves, such as an `ask` whose choices route to the next step and to `discard`
([Approvals and decisions](../the-company/approvals-and-decisions.md#an-approval-is-a-step)).

### How a step ends: its exit

Every step's run that ends on its own takes an exit, which troupe records with its end. A run cancelled with Ctrl-C
takes none. Each step has troupe's two exits, and its own:

- **`failed`**: it failed, crashed or couldn't start. troupe takes it.
- **`timeout`**: its time ran out: its `timeout`, or an ask's or wait-for's [time limit](#give-a-question-a-time-limit).
  troupe takes it.
- **`done`**, a step's one exit of its own when `next` names one step or end, or gives none: it succeeded.
- **Exits you name**, when `next` is a map: `approve`, `amend` and `reject`, say. Each name is lowercase letters,
  digits and `-`, starting with a letter.

`next` says where each one goes: on to a step, or to one of the built-in ends.

| End | What it does |
|---|---|
| `land` | Lands the work there, through troupe's [landing check](../the-company/approvals-and-decisions.md#the-landing-check), as a step with no `next` does. The performance ends `completed` |
| `discard` | Throws the work away: the performance ends `rejected`, its worktrees are removed, and your files don't change |
| `stop` | Ends the performance `stopped`, with nothing after it run and its work held, for `troupe accept <performance>` or `troupe discard <performance>` |

`failed` and `timeout` that `next` doesn't route end the performance with the work so far held, as `stop` does:
`failed`, or `timed-out` for a `timeout`. Either can go on to a step instead, such as one that fixes what failed, or
to `discard` or `stop`, but never to `land`: a step that failed or timed out didn't do what it was asked, so its
work never lands.

### Branch on an exit

A step of several exits branches the flow. Here the reviewer approves the work, which lands, asks for a rewrite, or
rejects it, which throws it away, and a failed write goes to a step that fixes it:

```yaml
start: write
steps:
  write:
    performer: writer
    next:
      done: review
      failed: fix
  fix:
    performer: fixer
    next: review
  review:
    performer: reviewer
    direction: Review what the writer changed.
    next:
      approve: land
      amend: rewrite
      reject: discard
  rewrite:
    performer: writer
    direction: Rewrite it as the review says.
```

The steps that run are the ones the exits reach, so one performance of this flow runs `write`, `review` and
`rewrite`, and another `write`, `fix` and `review`. The work follows the exit its run took: after `approve`, troupe's
landing check lands it; after `amend`, it goes on to `rewrite`, which builds on it. `troupe status` shows the exit
each run took, where it went, and its reason.

A map that routes only `failed` and `timeout`, such as `next: {failed: fix}`, leaves the step its one exit `done`,
which lands the work. An exit may also lead back to a step that already ran, such as `amend: write`, as long as the
loop has a way out: some exit, other than `failed` and `timeout`, that leaves it. [Loop until
approved](loop-until-approved.md) builds one.

### Let the agent choose: the Finish tool

When an actor's step has more than one exit of its own, its agent chooses which it takes. troupe offers it the
**Finish** tool, whose `exit` is one of the step's exits and whose `reason` says why, and tells it so in its
brief. It can call Finish more than once as its work goes; the last exit chosen is the one taken. troupe records the
agent as who chose it, with its reason.

- **An agent that ends its turn without calling Finish** fails the step: it takes `failed`, with the reason
  `exit-not-chosen`.
- **An exit the step doesn't have** is refused when the agent calls Finish, and it can call it again.
- **A step with one exit of its own** offers no Finish: its run takes that exit when it succeeds.

Every runner troupe ships offers Finish. A step of several exits whose actor's runner doesn't offer the step tools
is refused before anything is recorded, naming the step and the runner, whether you perform it or rehearse it.

### Name a role, not an agent

A step's `performer` can be a role an agent holds, so a flow says what the step needs rather than which agent does it:

```yaml
start: write
steps:
  write:
    performer: writer
    next: review
  review:
    performer: editor        # held by the agent claude-editor
    next:
      approve: land
      reject: discard
```

The step runs the agent that holds the role, exactly as if it named it: its runner, effects and outputs, and the
step's exits on its Finish tool. To run an agent, the role must be held by exactly one agent and no person, and the
agent must work in a worktree ([Configure roles](configure-roles.md#give-a-role-to-an-agent)). A role only people hold
makes the step a person's instead: troupe stops at it, and whoever holds the role does it ([Do a step
yourself](do-a-step-yourself.md)). A role nobody holds is refused while people are configured; with no people
configured, it's a person's step anyone does. troupe settles which agent when the performance starts, so changing
who holds the role later doesn't change a performance already going.

Rehearsing shows it, `performer: editor (held by agent claude-editor)`, and perform says
`troupe: step review: run <id> starting (claude-editor, as editor)`. Its [lineage](../the-company/lineage.md) records
the exit the step took with the role, and `holder: true` because the agent holds it. Status and logs read `exit: approve ("reads well") by claude-editor, as editor, to land`.

## Wait between steps

A step can run a [tool](../the-company/flows.md#tool-steps) instead of an actor, with its inputs under `with`.
`wait` waits for a duration, written in days, hours, minutes and seconds, in that order, each with its unit (`90m`,
`1h30m`, `2d`):

```yaml
start: write
steps:
  write:
    performer: writer
    next: pause
  pause:
    tool: wait
    with:
      for: 1h
    next: review
  review:
    performer: reviewer
```

A tool step has:

| Field | Required | What it is |
|---|---|---|
| `tool` | Yes | The tool the step runs: `wait`, `wait-until`, `ask` or `wait-for` |
| `next` | No | Where the step goes when it's done: a step's id or an end, or a map of its `done`, `failed` and `timeout` exits. Without it, this step ends the flow |
| `with` | Depends | The tool's inputs. `wait` needs `for`, the duration to wait. `wait-until` needs `until`, and takes `zone`. Each is written out, or [a reference](#inputs-and-references). `ask` needs `headline` and `answer`, and a `synopsis` or `detail`, all written out. `wait-for` needs `source`, `pr` and `transition`, and takes `repo` |

`troupe perform review` stops at the wait with exit 4 until it's due; then `troupe resume <performance>` carries it
on. A wait of `0s` doesn't pause.

## Wait until a time

`wait-until` waits until a time of day or a timestamp:

```yaml
start: write
steps:
  write:
    performer: writer
    next: morning
  morning:
    tool: wait-until
    with:
      until: "09:00"
    next: review
  review:
    performer: reviewer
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
flow. `troupe status` shows `step morning (wait-until): waiting until 2026-12-07 09:00`, with the date when it isn't
today.

Quote the time in YAML: `"09:00"`. YAML reads an unquoted timestamp with seconds, such as `2026-12-12T09:00:00Z`, as
a date rather than as the text you wrote, and troupe refuses it, saying to quote it.

## Let an actor wait mid-step

A wait step waits between steps. An agent can also wait in the middle of its own step, when it's the one that knows
it has to: a tester that has started a slow build, say. Give its actor `tools` (see
[Roles and actors](../the-company/roles-and-actors.md#actors-today)), or give one step its own list:

```yaml
start: write
steps:
  write:
    performer: writer
    tools: [wait]
    next: test
  test:
    performer: tester
    tools: []
```

A step's `tools` replaces its actor's list for that step: here `writer` may wait whatever it lists, and `tester` may
not, whatever it lists. Without `tools`, a step uses its actor's. A tool step takes no `tools`, and runs whatever
tools any actor lists.

When the agent calls `wait`, its run pauses and the flow waits with it: `troupe perform` stops with exit 4, and
`troupe status` shows `step write: writer called wait: waiting until 14:32`. `troupe resume <performance>` carries the
same run on once it's due, with its conversation, and the step ends as it would have without the pause, going on
to the next step. `--now --reason TEXT` cuts the wait short, and `troupe discard <performance>` ends the flow.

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
start: first
steps:
  first:
    tool: wait
    with:
      for: {input: delay}
    next: second
  second:
    tool: wait
    with:
      for: {step: first, output: for}
```

```sh
troupe perform pause-twice --input delay=0s
```

- **`{input: <name>}`** is the flow's input of that name, as `--input` gave it.
- **`{step: <id>, output: <name>}`** is the named output of the earlier step with that id, as its run recorded it.
  Earlier means before it on the path from `start`.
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

- **`.troupe/performance/<seq>-<step>/step.json`**: the step's id (`step`), its `seq` (its place in the order the
  steps ran, from 1, which numbers its folder too: `1-write/`), its kind (`actor`, `tool` or `person`), its
  `performer` (an actor, or the role a person did the step for) or its `tool`, its inputs and outputs as typed values
  (an ask's answer as JSON of its shape), its status (its outcome and, for an actor's or a person's step, what was
  done with its changes) and its `exit`, when its run took one. A person's step someone did also has `person`:
  who did it (`by`) and whether they hold its role (`holder`). Its shape is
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
start: deploy
steps:
  deploy:
    performer: deployer
    next: settle
  settle:
    tool: wait
    with:
      for: {step: deploy, output: settle}
    next: check
  check:
    performer: checker
```

troupe checks the reference when the flow is set: `deployer` must declare `settle`, and a duration must fit `for`.
It resolves it when the step starts, from what `deployer`'s run recorded. An optional output the run didn't set ends
the step `could-not-start` with `run.reference-refused`, naming the reference, and the flow stops there. The next
step's brief lists the outputs too, such as `Outputs: settle: 10m`.

## Ask a question

`ask` asks a role a [question](../the-company/escalation.md), and the flow waits for its answer:

```yaml
start: write
steps:
  write:
    performer: writer
    next: confirm
  confirm:
    tool: ask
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
    next: review
  review:
    performer: reviewer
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
carries it on. With a plain `next`, the flow's steps run whatever the answer: the ask exits `done`, and the next step
is told the answer and acts on it as its instructions say. To send every question in the theatre to one role, set it
once:

```sh
troupe config set theatre.questions.to=director
```

The theatre's settings are in `.troupe/theatre.yaml`. A step's `to` overrides it.

A later tool step can [name](#inputs-and-references) an ask's `reason`, `by` or `role`, each text. Its
`answer` is JSON of the question's answer type rather than a typed value, so naming it is refused.

### Branch on the answer

An ask whose answer is a `choice` of one option, or `yes-no`, can take its answer as its exit: its `next` names each
option, or `yes` and `no`, and where each goes. Here the director's answer lands the work or throws it away:

```yaml
start: write
steps:
  write:
    performer: writer
    next: confirm
  confirm:
    tool: ask
    with:
      headline: Ship the writer's change?
      synopsis: writer changed the CLI's flags.
      answer:
        type: choice
        options:
          - label: keep
          - label: throw-away
    next:
      keep: land
      throw-away: discard
```

`troupe answer <performance> throw-away --reason "not this one"` takes the exit `throw-away`, with the person who
answered as who chose it and their reason, and the performance ends `rejected`; it exits 1, as nothing landed.
Its exits must be exactly the answer's options, whatever order you write them in, and an answer of another type, such
as `text`, takes only a plain `next`.

### Give a question a time limit

A question waits for its answer for as long as it takes. To let an unattended flow carry on, or stop cleanly, set a
time limit on the step, beside `tool:` rather than in `with`, because `with` is the question itself. Once its
deadline has passed, `troupe resume` takes the step's `timeout` exit, which its `next` can route:

```yaml
  confirm:
    tool: ask
    timeout: 2d
    with:
      headline: Ship the writer's change?
      ...
    next:
      keep: land
      throw-away: discard
      timeout: discard
```

| Setting | What it is |
|---|---|
| `timeout` | How long the question waits, as a duration such as `90m` or `2d`, or `never` for no limit even when the theatre sets one |

Unrouted, the `timeout` exit ends the performance `timed-out`, the work so far held for `troupe accept` or
`troupe discard`. An ask step takes no `onTimeout`: one is refused, with the fix that routes its `timeout` exit,
`troupe config set flows.<flow>.steps.<step>.next.timeout <step or end>`.

To give every question in the theatre a limit, set it once. A step's own `timeout` overrides it:

```sh
troupe config set theatre.questions.timeout=1d
```

The theatre's `questions.onTimeout`, `recommendation` or `fail`, applies only to the questions an agent asks
[mid-step](#let-an-actor-wait-mid-step): there, resume takes the recommendation as the answer, or fails the step. A
limit that would take a recommendation the question doesn't have is refused.
[Escalation](../the-company/escalation.md#when-nobody-answers-in-time) says what resume does at and after the
deadline.

## Wait for a pull request

`wait-for` waits for something to happen to a pull request outside troupe: opened, ready for review, blocked, merged
or closed. Here the writer opens a pull request and says its number with an [output](#an-actors-outputs), and the flow
waits for someone to merge it before the reviewer starts:

```yaml
start: write
steps:
  write:
    performer: writer
    next: merge
  merge:
    tool: wait-for
    with:
      source: github
      pr: {step: write, output: pr}
      transition: merged
    next: review
  review:
    performer: reviewer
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
3f2a9c1e  release  step merge (wait-for): waiting for PR #12 to merge (open, checked 10:42)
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

A wait-for waits as long as it takes. Give it a limit beside `tool:`, as a question's is, and the step takes its
`timeout` exit once it has passed and troupe still hasn't seen it happen:

```yaml
  merge:
    tool: wait-for
    timeout: 2d
    with:
      source: github
      pr: 12
      transition: merged
```

Its `next` can route `timeout`, such as `next: {done: review, timeout: chase}`; unrouted, the performance ends
`timed-out`. A wait-for step takes no `onTimeout`. A resume after the deadline still asks the source, and if it has
happened by then, the step exits `done` and the flow carries on. To give every wait in the theatre a limit, set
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
no question and asks no source. It shows the step the flow starts at, then every step an exit reaches, as it would
start, with each of its exits and where it goes: the next step, `land`, `discard` or `stop`, or the performance's
end, such as `failed → ends failed` and `timeout → ends timed-out` when they're unrouted. An actor's step shows its
runner, stage, effects and workspace. A person's step shows the role and who holds it, `performer: editor (done by
a person who holds it: ada, sam)`, with what it's told and its timeout, and no runner or workspace ([Do a step
yourself](do-a-step-yourself.md)). A tool's step shows its inputs, and what it would work out as it starts:

- an `ask`: who it would go to (`to`), and its time limit, each with where it came from;
- a `wait-for`: its time limit, the source and the endpoint troupe would ask, the repository (the step's `repo`, or
  your `origin` remote), and where its credential would come from. It never shows the credential, and never runs
  `gh` to find one. When the repository can't be named, or a source setting can't be used, it shows the notice the
  step would fail or pause with.

For a flow of an actor's step, two waits, a wait-until, an ask and a wait-for, given its input `delay`:

```text
$ troupe perform cues --input delay=5m --rehearse
would perform the flow cues, 6 steps
start: write
step write: would perform writer
    runner: scripted
    ...
  exits: done → pause, failed → ends failed, timeout → ends timed-out
step pause: would run the tool wait (for 5m)
  exits: done → morning, failed → ends failed, timeout → ends timed-out
step morning: would run the tool wait-until (until 09:00:00 Europe/London, zone Europe/London)
  exits: done → ship, failed → ends failed, timeout → ends timed-out
step ship: would run the tool ask (answer yes-no, headline Ship it?, synopsis The build is done.)
    to: director (default)
    timeout: 1h (step), then exits timeout
  exits: done → merge, failed → ends failed, timeout → ends timed-out
step merge: would run the tool wait-for (pr 12, source github, transition merged)
    timeout: 2h (step), then exits timeout
    source: github at https://api.github.com (default)
    repository: git@github.com:acme/app.git (origin remote)
    credential: GITHUB_TOKEN (default, not set), else the gh login (default, not asked in a rehearsal)
  exits: done → again, failed → ends failed, timeout → ends timed-out
step again: would run the tool wait (for from step pause's for)
  exits: done → land, failed → ends failed, timeout → ends timed-out
Rehearsal: nothing was started or recorded.
```

It exits 3. Anything a perform would refuse before a step starts, such as a missing input or a reference to an
output the step doesn't have, the rehearsal refuses with the same code.

## What a flow must hold

troupe refuses a flow it couldn't perform, when you set it or when it sweeps a hand edit, naming the flow, the step
and what's wrong:

- **At least one step.**
- **Steps are a map by id.** A list of steps is refused, with a fix that shows the same steps as a map, with `start`
  and each `next`. A step's key is its id, so a step takes no `id` field, and it names its actor with `performer`,
  not `actor`.
- **A `start`, when the flow has more than one step**, naming one of its steps.
- **Each `next`, and each exit in it, names one step of the flow or one of the ends `land`, `discard` and `stop`**,
  not a list of them, and not nothing. The fix names the ends and the flow's steps.
- **Exit names follow the name rule**: lowercase letters, digits and `-`, starting with a letter. A tool step other
  than an ask takes only `done`, `failed` and `timeout`, and an ask's named exits are exactly its answer's options,
  for a choice of one option or yes-no.
- **`failed` and `timeout` never go to `land`**: a step that failed or timed out never lands its work.
- **An ask or wait-for step takes no `onTimeout`**: its deadline takes its `timeout` exit, which `next` routes.
- **Every step is reached from `start`** by following its exits, and **every loop has a way out**: an exit may lead
  back to an earlier step, but `write → review → write` with no other exit is refused, naming the loop and the fix
  ([Loop until approved](loop-until-approved.md)). A merge whose sides each keep the flow whole, but together leave a
  step unreached or a loop with no way out, is a conflict.
- **A step's `visits`, when it sets one, is a whole number from 1**: its visit limit, which it can only lower from
  `TROUPE_SETTING_STEP_VISITS`.
- **Each step names a performer or a tool, not both.** A tool step takes no `direction`, `runs` or `tools`.
- **No step has `approvers`**, and no actor has them either: an approval is a step of its own.
- **No step has `runs.timeout`.** A step's run timeout is its `timeout`, and the refusal gives the command that sets
  it.
- **Each step names an actor your config has, a role, or a tool troupe has.** A role must be held by exactly one
  agent and no person, or only by people, which makes the step a person's; a role nobody holds is refused while
  people are configured, and with no people configured it's a person's step anyone does. Removing an actor a flow
  uses is refused too, naming the flow and the step, and so is taking a step's role from its last holder.
- **A step's id is a name**, as an actor's is, and not one troupe reserves.
- **A tool step's inputs are the ones it declares, each of its type.** A missing, unknown or malformed input is
  refused, naming the input and what it takes, never repeating the value. An ask's recommendation must be a valid
  answer, and its `to` a role a question can go to.
- **A flow's inputs are named as actors are, each with a type declaration troupe accepts.** An input a reference
  names can't be removed while a step names it.
- **A reference names something that will be there**: an input the flow declares, or an output the tool or actor of
  a step before it on the path from `start` declares.
- **A reference's type fits the input it fills.** A duration fills a duration, and a choice fills a choice whose
  labels include all of its own. Bounds are checked on the value, when the step runs.
- **Each step's actor works in its own worktree.** A flow's steps build on each other away from your files, so an
  actor that works in the theatre (`workspace: theatre`) can't be a step. A person's step has a worktree of its own
  too, on the step's branch.
- **A flow's name isn't an actor's or a role's.** Actors, roles and flows share one set of names, the built-in
  `director` included, so `troupe perform <name>` knows which to run. `troupe`, `land`, `discard` and `stop` are
  reserved, so no flow, and no step, can take them either.

The same actor can perform more than one step: `draft` and `redraft` can both have `performer: writer`.

## Rename a flow, or its actors

`troupe config mv flows.review flows.check` renames a flow and moves its file. Renaming an actor, with
`troupe config mv actors.writer actors.author`, also sets the `performer` of every flow step it performs, in the same
change.
