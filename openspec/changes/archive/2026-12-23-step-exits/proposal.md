# Proposal: named exits, the finishing tool and the built-in ends

Issue: troupe-run/troupe#897, slice 3 of 0.8.0 ("Flow graph", under #881). It builds on S1 (#895, shared names) and
S2 (#896, the steps map, archived change `flow-steps-map`). The owner decided the shape on 2026-12-22
([#881 decisions](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933134824), and the
[old-records rule](https://github.com/troupe-run/troupe/issues/881#issuecomment-7933811275)). Through the orchestrator
the same day, the owner added a third built-in end, `land`, and decided Q3 (an ask's or wait-for's deadline takes its
`timeout` exit) and Q4 (`stop` ends a performance `stopped`); the orchestrator took the recommendations on Q1, Q2 and
Q5 to Q8 (design D1 to D10).

## Why

After S2 a step has one way on, `done`, so a step can't say what it decided. An editor can't send work back to the
writer or throw it away, and an approval can only be today's gate. 0.8.0 makes an approval an ordinary step whose
exits are its outcomes (#660). This slice gives a step several named exits, each routed to a step or a built-in end,
and an agent a tool that can only pick one of them. Today's gates stay at each step's end until S5 (#898), so troupe
keeps working after this merges. S5 builds on this slice, and so does its audition flow, which ends in an ask step
whose choices are `keep` and `throw-away`.

## What Changes

- **BREAKING (config):** a step's `next` is one step or end (`next: review`, the single exit `done`), or a map of
  named exits (`next: {approve: land, amend: rewrite, reject: discard}`).
  - `failed` and `timeout` always exist and may be keys of the map, to route them.
  - Each exit names exactly one step or a built-in end, never a list or nothing.
  - A map with only `failed` and `timeout` keeps the single exit `done`, which lands.
  - Tool steps (wait, wait-until, wait-for) take only `done`, `failed` and `timeout`.
  - Steps may branch. A cycle is still refused: loops are S4 (#899).
- **Three built-in ends**, reserved like `troupe`: `land`, `discard` and `stop` (`troupe.core.config.names`).
  - `land` lands the work there. Leaving `next` out still lands.
  - `discard` ends the performance `rejected`, removes its worktrees, and leaves your files unchanged.
  - `stop` ends it at once with its work held, settled by `troupe accept` or `troupe discard` ending it `stopped`.
- **BREAKING (outcome):** `stop` ends a performance with a new outcome, `stopped`. An unrouted `timeout` ends the performance with a new outcome, **`timed-out`**, with its
  work held. A run that times out no longer ends its performance `failed`. An unrouted `failed` ends it `failed`, as
  today.
- **The finishing tool, `Finish`:** an agent at a step with several exits is offered `Finish {exit, reason}`.
  - `exit` is an enum of the step's own exits, so the agent can't invent one. `failed` and `timeout` are troupe's.
  - `reason` is required. A later call replaces an earlier one.
  - A run that ends `succeeded` without a call exits `failed`, with reason `exit-not-chosen`. A run that fails or
    times out exits `failed` or `timeout` whatever it chose.
  - A step with one exit offers no tool: success takes it.
  - A runner that can't offer the step tools is refused for a step with several exits.
- **An ask step's choices are its exits:** a map `next`'s keys must be the answer's options (a `choice` of one, with
  no `other`) or `yes` and `no`. The answer exits by the option chosen, and the next step is told the answer as
  today. An ask step with a plain `next` takes any answer type, and exits `done`. An ask's or wait-for's deadline
  always exits `timeout`, which may be routed; `onTimeout` on either step is refused with the fix that routes it.
  Mid-step questions keep `questions.onTimeout`.
- **Gates in this slice:** a gate runs only after an exit that routes to a step or to `land`. `discard`, `stop` and
  unrouted `failed` and `timeout` reach no gate. Whether a step's gate lands the work, lets it go on, or keeps it until
  the flow's end now follows the exit it took, not its place.
- **Step references:** a step may read an earlier step's output only when that step is on every path from `start` to
  it. Otherwise it's refused when the flow is set.
- **Lineage:**
  - `Run.Exited` takes any exit the step declares, with its reason: Finish's, or the error's for `failed`.
  - The next step's `Run.Started.came_from` names the exit it came from.
  - The landing event's `approvals` lists one entry per step on its path, `{step, visit, exit, actor, at}`, then the
    gate's approvals as today. It's built in one function, which S5 changes to troupe's own landing outcome.
  - `Performance.Started` records each step's exits and their routes, the built-in ends included.
- **Rehearsal** shows each step's exits and where each goes: `approve → land`, `amend → rewrite`,
  `reject → discard`, `failed → ends failed`, `timeout → ends timed-out`.
- **Records from before this change** follow the 0.8.0 rule: ended performances read as history, and an open one is
  refused with `performance.recorded-before`, fix `troupe discard <id>`.
- **Docs:** flows and building a flow, the step tools (Finish), the config reference, events, the glossary's *exit*,
  and the exit-code table.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `flows`: `next` as a map of exits, routing `failed` and `timeout`, the built-in ends, branches, gates by the exit
  taken, the landing by the exit, rehearsal of exits, `Run.Exited`'s named exits.
- `step-tools`: the Finish tool, offered at a step with several exits, its enum, its reason, and its result.
- `runner-protocol`: `run/start` carries the step's exits, and the result carries the exit chosen.
- `questions`: an ask step's choices are its exits; the answer takes its exit.
- `question-limits`, `wait-for`: a deadline exits `timeout`, routed; a step's `onTimeout` is refused; an ask
  step's limit records no `onTimeout`.
- `performances`: the outcomes `timed-out` and `stopped`, the ends `discard` and `stop`, perform's exit code,
  and the start recording each step's exits.
- `lineage`: approvals come from a gate and from the exits on the landing's path.
- `step-references`: a referenced step is on every path from `start` to the step.
- `config`: `land` is a reserved name.
- `status-and-logs`: status names a performance's exit, end and the new outcomes.

## Impact

- `packages/troupe`:
  - config checks (`flow_graph`, `tool_steps`, `references`, `names`, `kind_checks`);
  - the plan (`runs/plan.py`): the route of each exit, not a single path;
  - the drive and recording (`perform`, `recording`, `tool_runs`, `parts`);
  - exits (`runs/exits.py`);
  - the decider (`flow`, `flow_turns`, `flow_asking`, `flow_paused`, `carry_on`, `resume`, `handling`);
  - the landing's approvals; the gate's reach (`gate.py`, only where an exit decides whether it runs);
  - queries, status, rehearsal, the CLI's lines and exit codes.
- `packages/troupe-plugin-sdk`: the Finish step tool, `RunStartParams.exits` and the result's `exit`.
- `plugins/runner-claude-code`: Finish through its MCP server and outputs file. The in-process runners take it
  through the SDK's `Tools`.
- `protocol/schemas`:
  - `config/flow`;
  - `events/run-exited`, `run-started`, `performance-started`, `performance-ended`;
  - `lineage` (approval entries);
  - `runner/` run-start, result and step tools;
  - `client/` results naming the outcome.

  It's a minor protocol bump, with the `BREAKING CHANGE:` footer.
- Collides with S5 (#898, being built at the same time) in the drive's end-of-step code and the landing's approvals.
  The orchestrator set the order: this merges first, and S5 rebases onto it.
