# Tasks: step-exits

## 1. Protocol

- [x] 1.1 Schemas (D11, D13):
  - `config/flow.schema.json`: `next` is a name or a map of names to names, on actor, ask, wait-for and tool steps.
  - `events/performance-started`: `exits` is any names, each route `{step}`, `{lands}`, `{end: discard|stop}` or
    `{ends: failed|timed-out}`; `next` is no longer written.
  - `events/run-exited`: `exit` is a name.
  - `events/run-started`: `came_from.exit` is a name.
  - `events/performance-ended`: `timed-out` and `stopped`.
  - `question`: a limit's `onTimeout` and `onTimeoutSource` optional (D9).
  - `lineage`: the exit approval, in a `oneOf` with the gate's.
  - `runner/run-start`: `exits`. `runner/result`: `exit`. `runner/step-tools`: Finish.
  - `client/`: the status, perform and question results that name an outcome or an exit.
  - Regenerate the packaged copies and the generated models.

  Verify: the strict protocol tests and the drift checks pass. Schema tests accept `next` as a name and as a map,
  refuse a list and an empty route, take every route shape, and take both approval shapes.

## 2. Config

- [x] 2.1 Reserve `land` (D1): add `LAND` to `config/names.py`'s `RESERVED_NAMES`, with its reason.
  Verify: unit tests for the `config` scenario "A role named land", and a step named `land`; S1's reserved-name
  suites pass unchanged.
- [x] 2.2 Exits in one reader (D1): `flow_graph.exits_of`, `choosable`, `order`, `dominates`, `reaches_by`; `path`
  removed and its callers moved; `graph_problems` over every exit's edge, its cycles naming exits.
  Verify: unit tests for every scenario of "A step's next names the step its done exit goes on to" and "Every step is
  reached from start, and no step reaches itself", including the merge conflict as an integration test. A hypothesis
  property: for any accepted branching flow, every step is reached, no walk meets a step twice, and `dominates`
  agrees with brute-force path enumeration.
- [x] 2.3 Shape checks (D1): `tool_steps` refuses a list or empty route with a fix naming `land`, `discard`, `stop`
  and the steps; a wait, wait-until or wait-for with a named exit.
  Verify: unit tests for "A list in next", "An exit routed to nothing", "A wait with a named exit".
- [x] 2.4 An ask's choices (D5): the check of an ask step's exits against its answer.
  Verify: unit tests for every scenario of "An ask step's choices are its exits"; a hypothesis property that an ask
  step built from any options and matching exits is accepted, and a mismatched one is refused naming both.
- [x] 2.5 References (D6): `references` by `dominates` and `reaches_by`.
  Verify: unit tests for every scenario of the `step-references` delta.

## 3. Plan and Finish

- [x] 3.1 The plan by step (D2): `plan_steps` returns `start`, the steps by id and their routes; `StepPosition` with
  `exits`, `choosable` and the gate function; `_routed` records every exit. The rehearsal shows every exit with its
  route.
  Verify: `performances` "The start of a flow with named exits" and `flows` "A rehearsal shows every exit" as
  integration tests; the existing plan and rehearsal suites pass.
- [x] 3.2 Finish in the SDK (D3): the step tool with its per-run enum, required reason, a later call replacing an
  earlier one, `RunStartParams.exits`, `ResultEvent.exit`, offered after `Output` only with `exits`.
  Verify: SDK unit tests for every scenario of "Finish is offered at a step of several exits" and "Finish checks its
  call, and the last choice wins"; the published-schema match test.
- [x] 3.3 Finish in troupe's runners (D3): the in-process runners through the SDK; Claude Code through its MCP
  server, outputs file and permission rules; the scripted runner's tool step.
  Verify: one test per runner (anthropic, openai, ollama, mistralrs, scripted) that a run calling Finish reports the
  exit; a fake-claude test that drives the MCP server's Finish to the result.
- [x] 3.4 The host and the plan (D3): `exits` sent for a step of several exits; `exit_error` (an exit not offered is
  a protocol violation); `RunFacts.exit` into the outcome; `part_data` drops a paused part's exit; a runner without
  step tools refused when planned, and `could-not-start` when it refuses the capability; the brief names the exits.
  Verify: unit tests for the `runner-protocol` scenarios, "Chosen before a pause", and the refusal scenarios as
  integration tests.

## 4. Exits, ends and the drive

- [x] 4.1 `exit_of` (D4): the table, `Exit` a name, the aggregate refusing an exit the step doesn't record;
  `Run.Exited`'s lineage by who chose.
  Verify: unit tests for each row of D4's table; a hypothesis property over outcomes, choices and step exits that
  `exit_of` gives a recorded exit or none, and never `done` at a step of several exits.
- [x] 4.2 The drive follows the route (D2): perform's step loop, `carry_on`, `resume` and answer plan from the latest
  run's exit; `came_from` names it; `FlowState` with the resolved routes, `next_of` and `gate_of`; the decider's
  index comparisons replaced.
  Verify: the `flows` scenarios "A branch not taken", "A failure routed", "An exit chosen", and `performances` "A run
  after a named exit" as integration tests; every existing flow suite passes; the hypothesis flow model with
  branching flows checks that recorded runs follow the routes.
- [x] 4.3 The ends (D7): `land`; `discard` in the run's end batch, sharing the discard decider row; `stop` with its
  work held (`stopped`, task 6.2); unrouted `failed` and `timeout` (`timed-out`); perform's exit code and lines.
  Verify: every scenario of "A flow ends at one of three built-in ends", "A step that stops", the `performances`
  outcome and exit-code scenarios, as integration tests; worktrees removed and files unchanged after a discard on
  Linux, macOS and Windows CI.
- [x] 4.4 Gates by exit (D8): `gate_of`; `reaches_gate` and the cue's text read it; a tool step's landing after a
  go-on approval.
  Verify: the `flows` scenarios "An exit that lands", "An exit that discards reaches no gate", "An ask after the work
  that discards it", "The same step, two exits", and the existing gate and landing suites.
- [x] 4.5 An ask's answer exits (D5): `flow_asking` gives the chosen exit.
  Verify: the `questions` scenarios "An answer that discards", "Yes or no", "A plain next" as integration tests.

## 5. Lineage and status

- [x] 5.1 The landing's approvals (D12): `path_approvals.landing_approvals`, the `ExitApproval` shape and its check,
  `record` calling it for the landing emit, `projections._answered` finding the gate's approval.
  Verify: every `lineage` scenario of the delta as integration tests; a lineage unit test for each approval shape and
  a malformed one.
- [x] 5.2 Status and logs (spec: status-and-logs delta): each run's exit, reason and route; ends and outcomes with
  their settle commands; JSON.
  Verify: the delta's scenarios as integration tests, JSON against its schema.

## 6. Deadlines and stop (owner, Q3 and Q4)

- [x] 6.1 Deadlines take the `timeout` exit (D9): an ask or wait-for step's `onTimeout` refused with the route fix;
  an ask step's limit resolved and recorded with no `onTimeout`; `flow_asking`'s and wait-for's deadline rows exit
  `timeout` and route; the question, status and rehearsal lines; config's recommendation-limit check removed for ask
  steps.
  Verify: every scenario of the `question-limits` and `wait-for` deltas as unit and integration tests; the
  question-limits suites pass for an agent's mid-step question.
- [x] 6.2 `stopped` (D10): the outcome in the schema and `Outcome`, the `stop` end, status's line, the exit code.
  Verify: "A step that stops", "A stopped performance" (performances and status-and-logs) as integration tests.

## 7. Docs and finish

- [x] 7.1 Docs: flows and building a flow (exits, ends, branches, Finish), the step tools page, the config
  reference, events, the CLI's exit codes, and the glossary's *exit*.
  Verify: the docs checks pass; every example flow in the docs is set in a docs test.
- [x] 7.2 The full check, with the slot.
  Verify: `uv run scripts/check.py` passes; mutation on the changed lines of `flow_graph`, `exits`, `path_approvals`
  and `step_tools` (local mutation runs, unit only).
