# Tasks: flow-steps-map

## 1. Protocol

- [x] 1.1 Schemas (D5, D13): `config/flow.schema.json` (`start`; `steps` an object of steps by name, `minProperties`
  1; an actor step's `performer`, `direction`, `next`, `timeout`, `tools`, `runs`; a tool step's `tool`, `with`,
  `next` and ask's and wait-for's `timeout`/`onTimeout`; no `id`, `actor` or `approvers`); a new
  `events/run-exited.schema.json`; `events/run-started` (`step` an id, required `seq`, optional
  `came_from {run, exit}`); `events/performance-started` (required `start`, `steps` an object with `next` and `exits`);
  `performance/step.schema.json` (`step` id, `seq`, `performer` or `tool`, `exit`; no `id`, `name`); client
  `perform-update`, `perform-result` (rehearsal `start`, each step's `step` and `next`), `run`, `status-result`,
  `question-result`, `init-result`; errors' `details.step` an id; packaged copies and generated models regenerated; the commit's
  `BREAKING CHANGE:` footer for the protocol CHANGELOG.
  Verify: the strict protocol tests and the packaged-copy and model drift checks pass; schema tests accept the map and
  refuse the list, `id`, `actor` and step `approvers`.

## 2. Config

- [x] 2.1 Test helpers on the map first (`flowtesting.flow`, `three_steps`, `resumetesting.configure`, `flowmodel`,
  `flow_decider_shared`, `settletesting`, `runtesting`), with `start` for several steps. Verify: the helpers' own
  tests pass; suites still on the list form fail only where they set a list by hand.
- [x] 2.2 Shape and refusals (D10): `tool_steps.step_shape_problems` over the map; the list form refused with the fix
  built from the list (ids, else actor or tool names, numbered on a clash); `actor:`, `id` and `approvers` in a step
  refused with their fixes; `runs.timeout` on a step refused with the `timeout` fix (D2); every problem at the step's
  own path. Verify: unit tests for each `flows` scenario under "The list form and a step's approvers, id and actor are
  refused" and "An actor step's timeout is its run's timeout", the fix's map for a list with ids, without and with a
  clash, and a hypothesis property that the fix's map, set, is accepted.
- [x] 2.3 Graph checks (D1, D11): `config/flow_graph.py` (`start` missing or naming no step, `next` naming no step, a
  list in `next`, unreachable steps, cycles named in order), each with `related` paths, called from `flow_problems`.
  Verify: unit tests for every scenario of "A flow of several steps names its first with start", "A step's next names
  the step its done exit goes on to" and "Every step is reached from start, and no step reaches itself", the merge
  conflict scenario as an integration test, and a hypothesis property that any accepted flow's `next` walk from
  `start` visits every step once.
- [x] 2.4 Performer and per-step checks: an actor step's performer exists and doesn't work in the theatre, its
  `tools` and `runs` checked as today, ask's recommendation check, all named by step id; `references` "earlier" by the
  path from `start` (D11). Verify: the `flows` "A flow's steps must be performable" and `step-references` scenarios
  as unit and integration tests.
- [x] 2.5 Reserved step ids (orchestrator, 2026-12-22): call S1's `troupe.core.config.names.reserved_problem` for each
  step id, with no list of our own. If #895 hasn't merged when the rest is ready, tell the orchestrator and hold; then
  rebase and do this task. Verify: unit test for "A reserved step id" with each reserved name.
- [x] 2.6 Renames (D10): an actor's rename emits `flows.<f>.steps.<id>.performer` per step; a role's rename emits each
  ask step's `with.to` per step, and no step approvers. Verify: the `config-renames` scenarios as integration tests,
  and the merge-renames unit suites updated.
- [x] 2.7 Files: the projection and writeback write the map (field order `$schema`, `inputs`, `start`, `steps`), a
  hand edit to one step swept as that step's change, and `troupe config set` of one step by path. Verify:
  `test_config_flows_files` and the hand-edit tests on the map; the `flows` "One step set by its path" scenario.
- [x] 2.8 The audition and init (D7): both actors keep `approvers: [director]`, the flow `review` with `start:
  lead`, steps `lead → reviewer`; init's result names `start` and each step's id, performer and approvers;
  `cli/init.py`'s notes read the map. Verify: the `auditions` and `client-protocol` scenarios, `test_init`,
  `test_cli_init`, and the scripted audition end to end exiting 4 at lead's gate, then reviewer's.

## 3. Plan and naming

- [x] 3.1 `plan_steps` walks the path from `start` (D9): `StepPosition` gains `step` and `next`, landing is the last
  actor step on the path, a one-actor perform's step is named for its actor (D6), the step layer of run limits takes
  the step's `timeout` (D2), every refusal names the step id. Carrying on plans from the step after the one that ended,
  by id. Verify: plan unit tests for path order independent of the map's key order (hypothesis over shuffled keys),
  landing, a one-actor plan, `perform --timeout` beating the step's `timeout`, and `test_perform_run_limits`.

## 4. Recording

- [x] 4.1 `Performance.Started` records `start` and the resolved steps with `next` and `exits` (D5); `Run.Started`
  records `step` (id), `seq` and `came_from`. Verify: `performances` scenarios "The start of an actor's performance",
  "The start of a flow's performance" and "A flow's second run" as integration tests, events checked against their
  schemas.
- [x] 4.2 `Run.Exited` (D3, D4): `runs/exits.py`'s `exit_of`, the aggregate's `exited` with its guards, recorded in the
  batch of every end (`recording`, `tool_runs`, the paused and asking ends, resume's deadline ends with `timeout`, a
  recommendation taken with `done`), none on a cancelled run. Verify: aggregate unit tests for each guard; integration
  tests for every scenario of "Every step's run records the exit it took" and the `question-limits` and `wait-for`
  timeout-exit scenarios; a hypothesis property over outcomes that `exit_of` and the batch agree.

## 5. perform's start decided (#591)

- [x] 5.1 `starting.decide_start` and the store check (D12): the start's emits from the decider, `recordable` planning new
  streams, checked before the first worktree, and run by the rehearsal. Verify: decider unit tests; integration tests
  for "A start the store would refuse", "A rehearsal the store would refuse" and "A start that can't be recorded"
  (no worktree made).
- [x] 5.2 Settle hints once (D12): `run.recording-failed` without its own `troupe discard`, `stopped_says` taking the
  hint from the decider for a flow and for one run. Verify: the scenarios of "An error names each settle command once,
  from the flow's decider", and `flowmodel`'s check, over every refusal and stopped flow its runs draw, that no fix
  names a settle command twice.

## 6. The decider and carrying on

- [x] 6.1 `FlowState` holds the resolved steps; `next_of` the one reader of a step's route; runs ordered by `seq` in
  `fold`, `handling`, `carry_on`, `resume` and queries; messages name step ids (D9). Verify: the flow decider unit
  suites (`test_flow_decider_*`) on ids, `flowmodel`'s property that order by `seq` is the path, and every
  `test_flows_*` integration suite passing.

## 7. History and the step tools

- [x] 7.1 History folders `<seq>-<step>/`, `step.json` as D5, briefs naming step ids; the plugin SDK's `step_tools`
  reading the new folders and `step.json`, `#<seq>`. Verify: the `flows` history and read-back scenarios, the
  `step-tools` and `tools` scenarios, `test_step_read_back`, `test_tool_briefs`, and the SDK's `test_step_tools`.

## 8. Records from before (D8)

- [x] 8.1 `runs/old_records.py`: an old performance known by its integer `step`; status and logs show an ended one
  marked `recorded by an older troupe`; every other command refuses an open one with `performance.recorded-before`
  (catalogued, fix `troupe discard <id>`), and discard settles it in record order. Verify: integration tests from a
  fixture store recorded in the old shape for each scenario of "A performance recorded by an older troupe reads as
  history, and only discard settles it", and a test that no event written after discard has the old shape.

## 9. What the CLI shows

- [x] 9.1 Lines by step id (Q9): perform's `step <id>: run <id> starting`, the rehearsal's `start` and exits, the
  waiting and asking lines (`step pause (wait): ...`, `step write: writer called wait: ...`, one actor's without a
  step), status, question and logs. Verify: the CLI unit suites (`test_cli_perform_unit`, `test_cli_render*`,
  `test_cli_queries_unit`, `test_cli_question_unit`, `test_cli_flow_lines_unit`), and the `pauses`, `questions`,
  `agent-questions`, `status-and-logs` and `wait-for` scenarios as integration tests.

## 10. Docs

- [x] 10.1 `stagecraft/build-a-flow.md`, `stagecraft/walk-through-every-cue.md`, `the-company/flows.md`,
  `the-company/performances-and-runs.md`, `opening-night/first-performance.md`, `prompt-book/cli.md`, the generated
  config reference and events pages, the SDK README, and the glossary's new *performer* and *exit* and updated
  *step*. Verify: the docs checks pass, the shown-output tests match, and `grep -rn "step [0-9]/[0-9]" docs` finds
  nothing.

## 11. Integration

- [x] 11.1 The full check passes with the slot (`uv run scripts/check.py`), with no `[size.allow]` ceiling raised.

## Workflow follow-up

- Open the draft pull request (`Closes #896`, `Closes #591`), naming D7's side effect for S5; act on Claude's review
  until clean; archive by amending the last commit; mark it ready.
- After the merge: check #896 and #591 closed and their cards Done, and #881 still open for S3 on.
