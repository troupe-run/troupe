# Proposal: a flow is a map of steps, each with a performer and a next step

Issue: troupe-run/troupe#896, slice 2 of 0.8.0 ("Flow graph", under #881). It also resolves troupe#591 (perform's start
decided by the flow decider). The owner decided the shape on 2026-12-22
([#881 decisions](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933134824)), and through the
orchestrator the same day: a flow of more than one step names its first with `start:` (Q1), and Q2 to Q9 (design D1
to D8, and D5's lines).

## Why

A flow is a list today, so the only way on from a step is the next item: there's nowhere to say where a step goes, and
nothing for S3's named exits, S4's loops or S5's approval steps to hang on. This slice turns `steps` into the map 0.8.0
builds on, with one exit (`done`) routed by `next`, names every step by its id instead of its place, and records each
step's exit. Today's gates stay at each step's end until S5 (#660), so troupe keeps working after this merges.

## What Changes

- **BREAKING (config):** `flows.<name>.steps` is a map keyed by step id. A step has `performer` (an actor, in this
  slice), `direction`, `next` (one step id, or none to land), `timeout`, `tools` and `runs`; a tool step keeps `tool`
  and `with` in place of `performer`. A flow of more than one step has `start:`, its first step; a one-step flow needs
  none. Each step is its own group, so a merge or a `config set` acts step by step.
- **Refused, with a fix that shows the map:** today's list form; a step's `approvers` (the actor's apply); a step's
  `id` (the key is the id); a step's `runs.timeout` (its `timeout` replaces it); a missing `start` in a flow of several
  steps; a `start` or `next` naming no step; a step nothing reaches from `start`; a cycle (S4 allows loops); a step id
  troupe reserves (S1's `reserved_problem`). Each names the flow, the step and the edge, when set, merged or swept.
- **An actor step's `timeout`** is its run's timeout. An actor's and the theatre's `runs.timeout` stay, and `perform
  --timeout` still wins. An ask's or wait-for's `timeout` is unchanged.
- **Exits:** every step's run that ends on its own records **`Run.Exited`**, in the batch of its `Run.Ended`: `done`,
  `failed` (with the reason) or `timeout`. A cancelled run records none. In this slice `failed` and `timeout` can't be
  routed: they end the performance `failed` with its work held, as today. An ask or wait-for whose time runs out with
  `onTimeout: fail` exits `timeout`; an ask whose limit takes the recommendation exits `done`.
- **`Run.Started` names its step by id** (`step: "review"`), with `seq`, the order it ran in, and
  `came_from: {run, exit}`, the run and exit it came from (absent on the first step). `Performance.Started` records
  `start` and the resolved steps, each with its id, performer or tool, `next` and exits.
- **perform's start is a decider row (#591):** from the plan, the config version it needs and the clone-local checks,
  the flow decider gives the start's emits; the store's `recordable` checks them before the first effect (the
  worktree), and the rehearsal runs the same check. Every settle command an error names comes from the decider once:
  `run.recording-failed` no longer names `troupe discard` itself as well.
- **Naming:** stderr reads `troupe: performance <id> (review, 2 steps) starting`, then `troupe: step write: run <id>
  starting`, with no `k/n`. History is `.troupe/performance/<seq>-<step>/`. `step.json`'s `step` is the id, beside
  `seq`, `performer` (or `tool`) and `exit`; its `id` and `name` go. The `Steps` tool's `#<n>` is the seq. A one-actor
  perform's single step is named for its actor.
- **Rehearsal** shows `start`, and each step's performer (or tool) and its exits: `done → <next>` or `done → lands`,
  and `failed`, `timeout` ending the performance.
- **The audition's flow** is `start: lead` with steps `lead → reviewer`, and no step names approvers; both actors
  keep `[director]`, so until S5 `troupe perform review` waits for director after `lead` too (owner, D7).
- **Records from before this change** (owner, Q8, the rule for every 0.8.0 slice): an ended old performance reads
  as history in status and logs, marked `recorded by an older troupe`; an open one is refused by every command but
  `troupe discard` with `performance.recorded-before`, fix `troupe discard <id>`. Nothing is written in the old shape.
- **Docs:** flows, building a flow, the config reference, events, the CLI page, and the glossary's *performer*,
  *exit* and *step*.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `flows`: the map, `start`, `performer`, `next`, the graph checks, `timeout`, exits and `Run.Exited`, naming by id,
  history folders and `step.json`, rehearsal.
- `performances`: the start's record (start, resolved steps), a run's start naming its step by id with `seq` and
  `came_from`, and the start decided by the flow decider (#591).
- `step-references`: a step's id is its key; "earlier" means before it on the path from `start`.
- `step-tools`: the `Steps` tool's folders and `#<n>` follow `<seq>-<step>`.
- `tools`: a tool step's history folder is `<seq>-<step>`; a tool step's time limit exits `timeout`.
- `pauses`, `agent-questions`, `questions`, `status-and-logs`: the `step k/n` wording becomes the step's id.
- `run-limits`: a step's `timeout` is the step layer's run timeout; `runs.timeout` on a step is refused.
- `config-renames`: an actor's rename sets each step's `performer`, one entry per step; a role's rename sets an ask
  step's `with.to` the same way, and has no step approvers left to set.
- `auditions`: the review flow's shape, and its gates now the actors'.
- `actors`: a flow step's approvers are refused by the flows rule, not the approvers-list rule.
- `question-limits`, `wait-for`: a deadline that fails a step exits `timeout`; wait-for's lines name the step id.
- `client-protocol`: init's result names the flow's `start` and each step's id and performer.

## Impact

- `packages/troupe`: config checks (`kind_checks`, `tool_steps`, `references`, `run_limit_checks`,
  `approver_checks`, `changes`, `projection`), the plan (`runs/plan.py`), the drive and recording (`perform`,
  `recording`, `tool_runs`), the decider and its folds (`flow`, `flow_paused`, `flow_asking`, `handling`, `carry_on`,
  `resume`), briefs and history, queries and status, client messages, the CLI's lines, `audition` and `init`.
- `packages/troupe-plugin-sdk`: `step_tools` reads `<seq>-<step>` folders and the new `step.json`.
- `protocol/schemas`: `config/flow`, `events/performance-started`, `events/run-started`, a new `events/run-exited`,
  `performance/step`, `client/perform-update`, `perform-result`, `run`, `status-result`, `question-result`,
  `init-result`, and the error schemas whose details carry a step number. A minor protocol bump.
- Docs, and the S1 dependency: the reserved step-id check calls `troupe.core.config.names.reserved_problem`, so this
  merges after #895.
