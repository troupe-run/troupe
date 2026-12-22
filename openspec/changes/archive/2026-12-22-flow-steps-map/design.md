# Design: flow-steps-map

## Context

See proposal.md for why. Today a flow's `steps` is a list (`config/generated/flow.py`, from
`protocol/schemas/config/flow.schema.json`), and everything after config works by a step's integer place:
`StepPosition(index, total, landing)` in `runs/plan.py`, `Run.Started.step: int`, `FlowState.steps: int` and
`step_of(view)` in the decider (`runs/flow.py`), runs sorted by that integer in queries, carry-on and handling,
`plan_steps(after=int)` for carrying a flow on, `.troupe/performance/<n>-<actor or tool>/` and `step.json`'s `step`
written by `runs/briefs.py` and parsed by the plugin SDK's `step_tools.py`. Config checks report every step's problem
at the whole `flows.<f>.steps` path, and an actor's or role's rename rewrites the whole list as one entry. The config
projection sorts every mapping's keys when it writes a file, so a map's written order isn't kept.

perform's start is recorded directly (`recording._start`: `person.record([...Performance.Started, Run.Started],
requires=config)`), not through the flow decider; its rehearsal checks nothing of the record; and
`run.recording-failed` names `troupe discard` in its own fix, while `stopped_says` may append the decider's hint too
(#591).

## Goals / Non-Goals

**Goals:**
- The map, `start`, `performer`, `next` and the graph checks, located at each step's own path, so a merge and a
  conflict are step by step.
- Steps named by id everywhere a person or a later step reads them; `seq` for the order things happened.
- `Run.Exited` on every run that ends on its own; `came_from` on every run after the first.
- perform's start decided by the flow decider and checked by the store before any effect (#591).
- troupe keeps working: today's gates at each step's end, and the landing, unchanged.

**Non-Goals:**
- Named exits, routing `failed` or `timeout`, the built-in ends and a `timed-out` outcome (S3); loops, visits and
  `visits:` (S4); removing gates and `approvers` (S5); roles as performers (S7, S8).
- A general graph walker in the drive. With one `next` per step and no cycles, the steps reachable from `start` are
  one path, and S2 runs that path (D9). S4 replaces the walk with visits.

## Decisions

The owner's decisions (2026-12-22, through the orchestrator) are D1 to D8; D9 on are this design's.

### D1. `start:` names a flow's first step (owner, Q1: A)

A flow with more than one step has a required `start`, a step id. A one-step flow may leave it out, and starts at its
only step; `troupe perform <actor>` is a one-step flow. Leaving `start` out of a flow of two or more is refused:
`flows.post: a flow of 2 steps says which starts it: troupe config set flows.post.start <step>`, listing the steps.
A `start` naming no step is refused as a bad `next` is. Reachability is checked from `start`. The rehearsal shows it.

Rejected: the one step nothing routes to (breaks once S4's `amend: write` routes back to the first step); inferring
with `start` as a fallback (two ways to say it, and adding a loop changes which one a flow needs); the map's written
order (not kept: the projection sorts keys, and a step set by path or merged lands anywhere).

### D2. A step's `timeout` replaces its `runs.timeout` (owner, Q2: A)

An actor step's `timeout` is its run's timeout, the step layer of run limits
(`runners/limit_layers.config_layers(step=...)`). `runs.timeout` on a step is refused:
`flows.post.steps.write.runs.timeout: a step's run timeout is its timeout: troupe config set
flows.post.steps.write.timeout 30m`. The step's other `runs` limits stay. An actor's and the theatre's `runs.timeout`
stay, and `perform --timeout` still wins over the step. An ask's and a wait-for's `timeout` keep their meaning.

### D3. A step's time running out exits `timeout` (owner, Q3: A)

A run that ends `timed-out` exits `timeout`. In S2 no exit but `done` can be routed, so `failed` and `timeout` end
the performance `failed`, its work held, as a failed or timed-out run does today: no new outcome until S3. An ask or
wait-for whose deadline passes with `onTimeout: fail` exits `timeout` (its run ends `failed` as today, with the
deadline's error); an ask whose limit takes the recommendation exits `done`. `onTimeout` stays until S3 settles ask's
exits.

### D4. `Run.Exited` is recorded with `Run.Ended` (owner, Q4: A)

A new event on the run's stream, `Run.Exited {exit, reason?}`, in the same batch as `Run.Ended`, never alone. The exit
is derived in one place, `runs/exits.py`'s `exit_of(outcome) -> Exit | None`:

| `Run.Ended` outcome | exit | reason |
|---|---|---|
| `succeeded` | `done` | none |
| `failed`, `crashed`, `could-not-start` | `failed` | the outcome's error code, or the outcome |
| `timed-out` | `timeout` | none |
| `cancelled` | none recorded | |

and the ask/wait-for deadline case of D3, which `flow_paused` and `flow_asking` give explicitly. The aggregate refuses
an exit before the end and a second exit (`run.out-of-sequence`), and records none for a cancelled run. Its lineage
is the end's, whoever recorded the end. Today's gate then runs on a `done` step as it
does now: the gate's events come after the exit.

### D5. A step is named by its id; `seq` is the order it ran (owner, Q5: A)

- `Run.Started.step` is the step id (a string). `Run.Started.seq` is the run's place in the order the performance's
  runs started, from 1. `Run.Started.came_from` is `{run, exit}`: the run before it on the path and the exit it took
  (`done` in S2); absent on the first step.
- `Performance.Started` records `start` and `steps` as a map by id, each `{performer | tool, next?, exits}`, with
  `approvers` and their source as today for a worktree actor step (the gate is still today's until S5). `exits` is
  each exit the step can take and where it goes, a route: `done` is `{step: <next>}`, or `{lands: true}` on the
  last step; `failed` and `timeout` are `{ends: failed}`.
- `step.json` holds `step` (id), `seq`, `kind`, `performer` (an actor step) or `tool`, `inputs`, `outputs`,
  `status` and `exit` (absent when its run recorded none). Its `id` and `name` go.
- History folders are `.troupe/performance/<seq>-<step>/`; the SDK's `Steps` tool takes the step id or `#<seq>`.
- stderr: `troupe: step <id>: run <run> starting`; the performance's line keeps `(<flow>, <n> steps)`. Waiting and
  asking lines (owner, Q9: A): `step pause (wait): waiting until 14:32`, the tool in brackets only when it isn't the
  id; `step write: writer called wait: ...` mid-step in a flow; `tester called wait: ...` for one actor; status's
  question line `step confirm asks director: ...`. Status JSON's cue names the step id.

### D6. A one-actor perform's step is named for its actor (owner, Q6: A)

`troupe perform writer` plans one step whose id is `writer`. Its history is `1-writer/`, and stderr keeps today's
line with no step prefix.

### D7. The audition's flow (owner, 2026-12-22: Q7 option B)

`troupe init --audition` keeps both actors at `approvers: [director]`, as today, and writes the flow `review`:
`start: lead`, `lead: {performer: lead, next: reviewer}`, `reviewer: {performer: reviewer, direction: <today's>}`.
No step names approvers, so each step's gate is its actor's. Until S5 moves approvals onto exits, `troupe perform
review` waits for director after `lead` as well as after `reviewer`; `troupe perform lead` on its own is unchanged.
S5 (#660) revisits this, to let the first step's clean work pass on by itself again. The PR body says so too.

### D8. Records from before this change: the 0.8.0 rule (owner, Q8: A)

The owner made this the rule for every 0.8.0 slice that changes what's recorded:

- **An ended old performance reads as history.** `troupe status` and `troupe logs` show it, its runs, outcome and
  logs as recorded, marked `recorded by an older troupe`, with no step names and nothing to do.
- **An open old performance is refused** by every command that would carry it on or settle it (approve, reject,
  resume, answer, accept, diff) with `performance.recorded-before`: `<id> was recorded by troupe before 0.8.0, which
  this troupe can't carry on`, fix `troupe discard <id>`. Status lists it with that fix.
- **`troupe discard` still works on it**: it needs only its runs and worktrees, read in record order.
- **`troupe logs` says so with a notice**, `performance.older-record`, naming `troupe discard <id>` while it's open.
- **One small reader for the old shape**, `runs/old_records.py`, used only by history (status, logs) and discard,
  stays until 1.0. Nothing new is ever written in the old shape, and no other code path reads it.

A record is old when its `Run.Started.step` is an integer (no `seq`). `fold` sorts a performance into `old` or
current once, and every command but status, logs and discard refuses an old one before deciding. Later slices that
change records add their own test for "old" to the same module and keep the same three rules.

### D9. The drive walks the path from `start`

`plan_steps` resolves the flow as at the performance's start into the path `start → next → …`: one `_StepPlan` or
`_ToolStepPlan` per step, in path order. `StepPosition` keeps `index`, `total` and `landing` (the last actor step on
the path) and gains `step` (the id) and `next` (the next id or None). In S2 a step runs once, so its path index is its
`seq`, and the decider's and drive's index arithmetic stays valid over the path; the places that read "the next step"
take it from the recorded `next` (`FlowState` gains the resolved steps, and `next_of(step)` is the one reader), so
S4 changes those rows, not their callers. Carrying a flow on (`carry_on.remaining`, `resume`) plans the path from
the step after the one that ended, by its place on the path, which is its run's `seq` in this slice. Runs are
ordered by `seq` wherever they were sorted by `step`.

Rejected: a general graph position in `FlowState` now. Nothing in S2 can reach a step twice or branch, so it would be
untested code S4 would redo with visits.

### D10. Each step is its own group in config

The schema's `steps` is `additionalProperties: {$ref: step}` with `propertyNames` the name rule, and `minProperties:
1`. Every check that names a step reports at `flows.<f>.steps.<id>` (or the field under it), and a check across steps
(`start`, `next`, reachability, cycle) names every path it read in `related`, so a merge that breaks it from either
side is a conflict. An actor's rename emits one entry per step it performs (`flows.<f>.steps.<id>.performer`), and a
role's rename one per ask step's `with.to`. The list form is refused before the schema runs, by `tool_steps`'s shape
check, with a fix showing the map built from the list given:

```
flows.post.steps: steps is a map of steps by id, not a list.
fix: write it as
  start: writer
  steps:
    writer: {performer: writer, next: reviewer}
    reviewer: {performer: reviewer}
```

using each step's `id`, else its actor or tool name, numbered when two would share one. `actor:` in a step is refused
with a fix naming `performer:`; `approvers` and `id` in a step likewise.

### D11. The graph checks live in one function

`config/flow_graph.py`'s `graph_problems(name, flow)` gives: a missing `start` (D1), a `start` or `next` naming no step,
a step not reachable from `start`, and a cycle (walking `next` from each step; a step met twice is a cycle, reported
once, naming its edges in order: `write → review → write`). The step-id reserved check calls S1's
`troupe.core.config.names.reserved_problem(kind, base, typed)`, with no list of its own: this change merges after
#895 (orchestrator, 2026-12-22). `references.reference_problems`' "earlier" becomes "before it on the path from
`start`", computed by the same walk, so a reference to a step after it, or one nothing reaches, is refused as today's
"a later step" is.

### D12. perform's start is a decider row (#591)

`starting.decide_start(Start) -> Allowed` (`runs/starting.py`) is pure: given the plan (performed, the resolved
steps and exits, direction reference, inputs, timeout), the config version and the first run's start, it gives the
emits for `Performance.Started` and the first `Run.Started`, in one batch, with the config version as the batch's
`requires`. A later run's start is decided the same way, without the performance's. The emits start new streams
(`Emit.new`).
The clone-local facts it needs (the performance lease, the home) are checks that run before it, as for every other
command. `recordable` is extended to plan a batch that starts streams (`BatchPlan.starts` and version 1 for a new
stream, where `plan_for` today requires the stream to exist), and runs before the first effect, the worktree; the
rehearsal runs `decide_start` and `recordable` too, so a rehearsal refuses what the record would.

Settle hints come from the decider once: `run.recording-failed`'s fix keeps the stopped error's own fix and no longer
adds `troupe discard <target>`; `stopped_says` appends the decider's hint (`flow.holder_fix`) for a flow, and for a
single run the hint the decider gives for that run (today's text, `troupe discard <run>`, now from the decider). A
test asserts no error's fix names a settle command twice.

### D13. Protocol

New `events/run-exited.schema.json`. `run-started`: `step` a string id, required `seq`, optional `came_from` (not
`from`, a Python keyword, which an event attribute can't be).
`performance-started`: `start` (required), `steps` an object. `performance/step.schema.json` as D5. Client messages:
perform updates' `step` becomes the id with `seq`; `steps` stays the count; status and question results name the step
id where they carried an integer; errors' `details.step` is the id. Every change is required where it appears; no
"absent: older record" forms (D8 aside). A minor protocol bump: the feat commit's `BREAKING CHANGE:` footer writes
the protocol CHANGELOG's entry (release-please).

## Risks / Trade-offs

- [The change touches most of the run modules at once] → Tasks go layer by layer (schema, config, plan, recording,
  decider, queries, CLI, docs), each with the existing flow test suites passing before the next; the shared test
  helpers (`flowtesting.flow`, `resumetesting.configure`, `flowmodel`) move to the map first, so every suite moves
  with them.
- [Index arithmetic over the path stays in the decider] → Valid while a step runs once; D9 puts "next" behind one
  reader, and the hypothesis flow model checks that order by `seq` matches the path.
- [The SDK and runners read history folders] → The SDK's reader and troupe's writer change in one commit, with the
  SDK's tests; runners don't parse folder names.
- [S1 isn't merged yet] → The reserved check is its own task; if S1 hasn't merged when the rest is ready, the
  orchestrator holds this PR until it lands, then it's rebased and the task done.
- [The audition's flow now waits for director after lead too] → Interim until S5; in D7 and the PR body.

## Migration Plan

None: pre-1.0, a list-form flow is refused with a fix that shows the map (D10), and records from before follow D8's
rule: history readable, an open one discarded.
