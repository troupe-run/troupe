# Design: step-exits

## Context

See proposal.md for why. After S2 (archived change `flow-steps-map`, D1 to D13):

- **Config.** A step's `next` is one step id (`config/flow_graph.py`: `next_of`, `path`, `graph_problems`). `path` is
  the one walk, and config's checks, `references`' "earlier" and the plan all read their order from it.
- **The plan.** `runs/plan.py`'s `plan_steps` gives one `_StepPlan` or `_ToolStepPlan` per step on that path, each
  with a `StepPosition(index, total, landing, step, next)`, where `landing` is the path's last actor step. Carrying a
  flow on plans the steps after the `after`th.
- **What's recorded.** `_routed` records each step's exits for `Performance.Started`: `done` goes to `{step}` or
  `{lands: true}`, and `failed` and `timeout` go to `{ends: failed}`. `runs/exits.py`'s `exit_of(outcome)` gives
  `done`, `failed` or `timeout`. `Run.Exited` is recorded with `Run.Ended`, its lineage the end's. `came_from` always
  says `done`.
- **The decider** (`runs/flow.py`, `flow_turns`, `flow_asking`, `flow_paused`, `carry_on`, `resume`) works by place:
  `FlowState.steps` (a count), `landing_step` (an index), `step_of(view)` (the seq), and "the run after this one".
  This holds while a step runs once and the path doesn't branch.
- **Gates.** A gate (`runs/gate.py`'s `reaches_gate(last=…)`, `flow_turns`) decides from the step's place whether it
  lands the work, lets it go on, or keeps it at the end (S2's D13).
- **Approvals.** `events/lineage.py`'s `Approval` is `{actor, role, holder, at}`. `runs/handling.record` gives an
  emit's `approved_as` as the one approval in its events' lineage.
- **Agent tools.** Agents get mid-step tools two ways:
  - Pausing tools (`ask`, `wait`, …) end a run part.
  - The SDK's step tools (`Steps`, `Output`, `troupe_plugin_sdk/step_tools.py`) keep state in the runner's `Tools`.
    That state travels in the result (`ResultEvent.outputs`), and the host checks it at the end
    (`core/runners/outputs.py`, `host.py`).
  - Claude Code offers the step tools through its MCP server, and writes outputs to a file the runner reads.
  - An `ask` call's `to` is the one per-run enum today (`tools.pausing_tool`).
  - Outputs from a paused part are dropped (`parts.part_data`, D14 of question-tools): only the last part's count.

S5 (#898, remove-gates) is being built at the same time. The orchestrator has set the order: this change merges first,
and S5 rebases onto it. The two meet in the drive's end-of-step code and in the landing's approvals.

## Goals / Non-Goals

**Goals:**
- Named exits, routed, with the three built-in ends. A flow may branch, and the drive follows the exit taken.
- Finish, offered by every troupe runner, and refused for a runner that can't offer it.
- An ask step's choices as its exits.
- The `timed-out` outcome.
- The landing's approvals listing the path.
- Today's gates keep working, decided by the exit taken.

**Non-Goals:**
- Loops and visits (S4, #899): a cycle is still refused, a step runs at most once, and `visit` is always 1.
- Removing gates, `approvers` and Keep/Discard (S5).
- A person choosing an exit (`troupe done --exit`, #882 and #901).
- Roles as performers (S7 and S8): an exit's approval entry has no role yet.
- troupe's landing outcome entry (`troupe: clean`): S5's, which replaces the gate part of the approvals.

## Decisions

D1 to D8 follow the orchestrator's answers to this change's Q1, Q2 and Q5 to Q8 (2026-12-22, "take A"), and the
owner's `land` (2026-12-22). D9 and D10 are the owner's (Q3, Q4: A, 2026-12-22). D11 onward are this design's.

### D1. Exits are read in one place

`config/flow_graph.py` gains `exits_of(step) -> dict[str, Route]`, the one reader of `next`:

- `next: X` is `{done: X}`.
- A map is taken as written.
- Absent, or a map with only `failed`/`timeout` keys, adds `done: land`.
- `failed` and `timeout` absent route to the end `failed` and `timed-out`.
- `choosable(step)` is the exits other than `failed` and `timeout`, in the order written.

A `Route` is a step id or one of `land`, `discard` and `stop`. The constant `LAND` joins `DISCARD` and `STOP` in
`config/names.py`'s `RESERVED_NAMES`.

`graph_problems` walks every exit's edge, for reachability and cycles, and names each edge with its exit when it
isn't `done`: `write → review → (amend) write`.

`path` goes. In its place:

- `order(flow)`, the steps in a topological order from `start`, for rehearsal and for reading steps by id;
- `dominates(flow, a, b)`: whether `a` is on every path from `start` to `b`;
- `reaches_by(flow, a, b, exits)`: whether `a` reaches `b` leaving by one of those exits.

`references` uses the last two (D6).

The schema's `next` is a `oneOf`: a name, or an object whose property names and values are names. An empty value or
a list is refused by the schema, with the fix written by `tool_steps`' shape check, which names `land`, `discard`,
`stop` and the flow's steps. Tool steps other than ask take only `done`, `failed` and `timeout` keys (the check is in
`tool_steps`).

Rejected: keeping `path` and adding branches beside it. Every caller would have to choose between them.

### D2. The plan is by step, and the drive follows the route

`plan_steps` returns the performed thing and a `Plan`:

- `start`;
- `steps`, the planned steps by id, every step reachable from `start`, each with its exits' routes;
- `route(step, exit) -> Route`.

`StepPosition` loses `index`, `total`, `landing` and `next`. It keeps `step`, and gains:

- `exits`, the resolved routes;
- `choosable`;
- `gate`, a function of the exit (D8).

The drive (`perform.py`'s step loop, `carry_on.remaining`, `resume`) starts at `start`. After each run it reads the
exit recorded, and takes `route(step, exit)`:

- a step: plan and run it, with `came_from = {run, exit}`;
- `land`: the landing;
- `discard`, `stop`, or the ends `failed` and `timed-out`: the performance's end (D7).

Carrying a flow on (approve, answer, resume) plans from the latest run's step and its recorded exit, by id, not from
`after=<seq>`. A tool step's inputs are typed only when it's planned to run, as today.

`FlowState` gains the resolved steps and routes, read from `Performance.Started`. Its readers are `next_of(state,
view)`, the step the latest exit routes to, and `gate_of(state, view)`. `FlowState.steps` stays the count of the
flow's steps, used only for "settled whole" (`multi`). Every index comparison in the decider (`landing_step`,
`at >= state.landing_step`, "the run after this one") is replaced by these readers. A step runs at most once, so
`seq` stays the order things ran, and nothing needs a visit.

Rejected: a general walker that S4 then rewrites with visits. The readers above are where S4's visit counting goes,
and they stay valid with one visit per step.

### D3. Finish: a step tool, its choice carried in the result (Q1: A)

- **The SDK.** `step_tools.py` gains `Finish`:
  - It takes `{exit, reason}`, with `reason` required and non-blank.
  - Its schema is built per run, with `exit` as an enum of `RunStartParams.exits`, as `ask`'s `to` is built today.
    The published `protocol/schemas/runner/step-tools.schema.json` gives `exit` as a name, which the run narrows.
  - It is offered by `Tools.offered()` when `exits` is present, after `Output`.
  - Its state is the last valid choice. A later call replaces it.
  - `ResultEvent.exit` is `{exit, reason}` or absent.
- **Claude Code.** It offers Finish through the effects server, which writes the choice to its own file,
  `exit.json`, beside the outputs file, and the runner adds it to the result as `exit`. Its permission rules allow
  `mcp__troupe__Finish`. A file of its own, not a key in the outputs file: the outputs file is the step's outputs
  object as the Output tool sets it, so an `exit` key there would read as an output named `exit`.
- **troupe.**
  - `perform.py` puts `exits` (`choosable`, when there are two or more) into the run's request.
  - The host's `exit_error`, beside `output_error`, turns a result's `exit` that run start didn't offer into a
    protocol violation.
  - `RunFacts.exit` carries the choice into the outcome's `result.exit`.
  - `part_data` drops `exit` from a paused part, as it drops outputs (spec: step-tools, "The exit chosen comes from
    the run's last part").
- **The plan.** A step with two or more choosable exits, on a runner whose registry entry has `step_tools=False`, is
  refused when planned (as outputs are). A runner that refuses the capability at the handshake ends the run
  `could-not-start`.
- **The brief.** For such a step, the brief names the exits and asks the agent to call Finish before ending its
  turn.

Rejected: a tool that ends the run when it's called (Q1 B). The agent couldn't write its brief after choosing.
Rejected: carrying a choice across a pause. That would need a new field on `Run.Paused`, and a seed in
`run/start.resume`, unlike outputs.

### D4. `exit_of` takes what was chosen

`exit_of(outcome, *, chosen, single, deadline_failed=False) -> Exited | None`. `Exit` becomes a name (`str`).

| End | Exit | Reason |
|---|---|---|
| succeeded, step with one choosable exit | that exit (`done` unless the map names another) | Finish's, if any |
| succeeded, several, chosen | the chosen exit | Finish's reason |
| succeeded, several, none chosen | `failed` | `exit-not-chosen` |
| timed-out, or a deadline that failed it | `timeout` | none |
| failed, crashed, could-not-start | `failed` | the error's code, or the outcome |
| cancelled | none recorded | |

An ask step's answer gives `chosen` from the answer (D5). The aggregate's `Run.exit` refuses an exit that the step's
recorded exits don't hold (`run.out-of-sequence`).

The lineage of `Run.Exited` names who chose (decision Q3):

- the agent's identity, for an agent's success;
- the person who answered, for an ask's answer;
- troupe, for `failed` and `timeout`.

`record`'s lineage roles (`agent`, `troupe`, `command`) give each, so `Run.Exited` may carry a different actor from
its batch's `Run.Ended`.

### D5. An ask step's choices are its exits (Q2: A)

`tool_steps` checks an ask step whose `exits_of` has choosable exits other than `done`:

- Its answer must be `choice` with one option and no `other` (labels must equal the exits), or `yes-no` (exits `yes`
  and `no`).
- A mismatch names the step, its exits and its options.

`flow_asking` turns the answer into `chosen`: the one label, or `yes`/`no`. A plain `next` exits `done` whatever the
answer. The answer's output, brief and `question.json` stay as they are. Whether a recommendation taken after the
deadline exits by its choice depends on D9.

### D6. A reference reads a step on every path to it (Q6: A)

`references.reference_problems` refuses a `{step: X}` reference at step S in either case:

- X doesn't dominate S;
- X reaches S leaving by `failed` or `timeout`, where X recorded no outputs.

Both go through D1's helpers, and each names the rule broken.

### D7. The ends are recorded in the run's end batch

- **`land`** lands the work as a step with no `next` does (D8).
- **`discard`** is recorded in the batch of the run's end, from `flow_turns.decide_step_end`:
  - `Run.ChangesDiscarded` on each run holding work, in the same form `troupe discard <performance>` records;
  - `Performance.Ended rejected`.

  Removing the worktrees then runs as the discard command's effects do. The decider row is shared with
  `flow.Discard`, so the two can't drift.
- **`stop`** ends the performance with its work held, settled by accept or discard through today's stopped-flow path
  (`flow_stopped`, "settled from the run that holds its work"). Its outcome is D10.
- **An unrouted `failed`** ends the performance `failed`, and an unrouted **`timeout`** ends it `timed-out`.
  `Performance.Ended`'s outcome enum gains `timed-out`, and `performance.py`'s `Outcome` with it.

Perform's exit code is 1 for `failed`, `timed-out` and `rejected`. Its standard output names the step, the exit and
the settle commands.

### D8. A gate follows the exit (Q5: A)

`gate_of(steps, step, exit)` gives one of four:

- `none`: the exit routes to `discard` or `stop`, or is `failed` or `timeout`, routed or not. A `failed` routed on to
  `fix` lets the work so far go on without a gate, as a failed step's work isn't offered for approval today.
- `lands`: the exit routes to `land`.
- `keeps`: the exit routes to a step from which no actor step can be reached.
- `goes-on`: the exit routes to a step from which an actor step can be reached.

`reaches_gate`'s `last` becomes the `gate_of` value. The cue's text (spec: flows, "A step's gate follows the exit it
took") and `_answer`'s "keeps the flow's work / lets its work go on" read it.

When a tool step's exit lands after a `goes-on` approval (an ask after writer, one of whose other exits routes on to an
actor step), the landing is troupe's check at the flow's end, as after a `keeps`: the landing step is the last actor run on
the path taken. This is the same row as today's landing after tool steps, found by run, not by index.

Rejected: a gate after every exit (Q5 B).

`failed` and `timeout` never route to `land` (Q9: A, 2026-12-22): as they reach no gate, landing there would land work
nobody approved. Config refuses it when the flow is set, with the fix `troupe config set
flows.<f>.steps.<s>.next.<exit> <step, discard or stop>`.

### D9. An ask's and a wait-for's deadline takes the `timeout` exit (owner, Q3: A)

The owner decided this on 2026-12-22, through the orchestrator.

- **An ask or wait-for step's deadline always exits `timeout`**, which the step may route
  (`next: {keep: land, throw-away: discard, timeout: discard}`). Unrouted, it ends the performance `timed-out`.
- **`onTimeout` on either step is refused** by `tool_steps.limit_problems`, with the fix `troupe config set
  flows.<f>.steps.<s>.next.timeout <step or end>`. This covers wait-for's `onTimeout: fail`, and replaces today's
  check that refused only `recommendation` there.
- **The theatre's and an actor's `questions.onTimeout` and `waitFor.onTimeout` stay**, for an agent's mid-step call
  only. `questions/limits.py` resolves an ask step's limit with no `onTimeout`.
- **What's recorded.** The recorded question's `limit` (`question.schema.json`) makes `onTimeout` and
  `onTimeoutSource` optional. They're absent exactly when the question is an ask step's.
- **What's shown.**
  - `troupe question`, status and the resume rehearsal say "exits timeout to `<route>`", reading the route from the
    performance's recorded exits.
  - `flow_asking`'s deadline row records the notice, the end `failed` and the exit `timeout`, then routes as D2 does.
- **What goes.** Config's check that an ask step's limit taking a recommendation has one goes (the `question-limits`
  REMOVED requirement). An agent's mid-step call keeps its own check, at call time, as today.

### D10. `stop` ends a performance `stopped` (owner, Q4: A)

The owner decided this on 2026-12-22, through the orchestrator.

- `Performance.Ended`'s outcome enum gains `stopped`, as does `performance.py`'s `Outcome`. It's recorded in the
  batch of the run's end, and its route is `{end: stop}` (D11).
- The work is held, and settled by `troupe accept <performance>` or `troupe discard <performance>` through the
  stopped-flow path.
- Status reads `p3 stopped at step review (exit hold): troupe accept p3 or troupe discard p3`.
- Perform exits 1.

### D11. What's recorded

- **`Performance.Started`'s step.** `exits` is an object of any exit names, each a route:
  - `{step}`;
  - `{lands: true}`;
  - `{end: "discard" | "stop"}`;
  - `{ends: "failed" | "timed-out"}`.

  `next` is no longer written: S2 records still read with it, and readers use `exits`.
- **`Run.Exited.exit`** is a name, no longer an enum.
- **`Run.Started.came_from.exit`** is a name.

An S2 performance's records are a subset of this shape, with routes `{step}`, `{lands}` and `{ends: failed}`. So an
open S2 performance carries on under its own recorded routes: a step whose `timeout` S2 recorded as `{ends: failed}`
still ends it `failed`. The old-records rule (S2's D8) doesn't need a new test of "old" for this slice. No older
troupe can have recorded a named exit.

### D12. The landing's approvals, in one function (Q8: A)

`runs/path_approvals.py`'s `landing_approvals(state, landing_run, gate: Approval | None) -> tuple[Approval | ExitApproval, ...]`
gives the approvals:

- one `ExitApproval` per run on the path, in `seq` order, `{step, visit: 1, exit, actor, at}`, with the actor and
  time from that run's `Run.Exited` lineage;
- then the gate's approval.

`handling.record` calls it for the emit that lands the work (an acceptance with `lands`). `Run.ChangesApproved`
between steps keeps its single gate approval.

- **The lineage schema.** `approval` becomes a `oneOf`: the gate approval as today, or an exit approval
  `{step, visit, exit, actor, at, role?, holder?}`. `_approvals_problem` checks both.
- **Readers.** `projections._answered` keeps reading the gate's approval, which is now the last gate entry, not
  `approvals[0]`.
- **Showing it.** Status and logs show the path.

S5 replaces only the `gate` argument and its entry (troupe's landing outcome), and nothing else needs to change.

### D13. Protocol

These schemas change:

- `config/flow`;
- `events/performance-started`, `run-exited`, `run-started`, `performance-ended` (`timed-out`, `stopped`);
- `lineage` (the exit approval); `question` (a limit's `onTimeout` optional, D9);
- `runner/run-start` (`exits`), `runner/result` (`exit`), `runner/step-tools` (Finish);
- `client/` status, perform and question results that name an outcome or an exit.

It's a minor protocol bump, with the feat commit's `BREAKING CHANGE:` footer.

## Risks / Trade-offs

- **[The decider's index arithmetic is everywhere]**
  - D2 replaces it with three readers, task by task, with the flow suites passing at each.
  - The hypothesis flow model (`flowmodel`) gains branching flows, and checks that the runs recorded follow the
    routes.
- **[S5 changes the same end-of-step code]** The order is set. D12 keeps approvals in one function, and the gate's
  reach is one function (`gate_of`), so S5 deletes rows rather than rewriting them.
- **[A choice made before a pause is lost]** It matches outputs. The brief and Finish's description say to call it
  last, and the failure names `exit-not-chosen`.
- **[A runner outside the repo]** One that takes `step-tools` but predates Finish would ignore `exits`, and its run
  would fail `exit-not-chosen`. This is pre-1.0, it's in the protocol CHANGELOG, and there are no such runners yet.
- **[`Run.Exited`'s lineage actor differs from its batch's]** `record` already mixes lineage roles in one batch (the
  agent's and troupe's), and the store checks each.

## Migration Plan

None. Before 1.0, `next` keeps its single-step form, a map is new, and S2's records carry on as D11 says.

## Open Questions

None.
