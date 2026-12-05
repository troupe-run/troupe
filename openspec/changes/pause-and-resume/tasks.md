# Tasks

## 1. The tool contract and registry

- [x] 1.1 Add `protocol/schemas/tool/declaration.schema.json` (design D1) and its row in `protocol/README.md`.
  Verify: the protocol strictness tests pass (`uv run pytest packages/troupe/tests -k "protocol and strict"`).
- [x] 1.2 Add `core/tools/` with the registry (`NAMES`, the declarations it has, reading a declaration whole) and
  `wait.json` (D1, D2). Tests: `wait.json` validates against the schema; reading it gives one required duration input
  `for`, outputs `for`, `due`, `resumed`, `early`, and `pauses: true`; an unknown name and a known-but-unavailable name
  each give their wording.
- [x] 1.3 `wait`'s implementation: inputs and a `Recording` give a cue due at start plus `for`, or an output when `0s`;
  its output on resume (`due`, `resumed`, `early`). Tests: on fixed instants, including a 30d wait and `0s`.

## 2. Tool steps in config

- [x] 2.1 `config/flow.schema.json`: a step is a `oneOf` actor step / tool step with `with` (D3). Verify: the schema
  tests and the config file tests pass.
- [x] 2.2 `flow_problems`: shape rules (exactly one of actor or tool, no direction or approvers on a tool step), tool
  names, `with` fields checked through `values.parse` without repeating a refused value, and actor rules for actor
  steps only (D3). `tzdata` joins troupe's dependencies. Tests: every scenario in tools' "A step names an actor or a
  tool", "A tool step's inputs are checked…", "There are four tool names", flows' "Only a flow's actor steps are
  checked as actors", and a sweep of a hand edit refusing as set does.

## 3. Recording a tool's run and a pause

- [ ] 3.1 The run aggregate: a start naming a tool (D4); `pause`, `resume`, a tool's end with its output and a
  `cancelled` end while paused, with their order guards (D6); an approval marked `atEnd`, after which a pass, a cue,
  an acceptance or a rejection may still follow (D13). Tests: runs' "A paused run records its pause and its resume"
  and "A run approved to keep at the end is settled at the landing" scenarios, and the start forms.
- [ ] 3.2 Event schemas: `run-started` and `run-ended` as `oneOf`, new `run-paused` and `run-resumed`,
  `run-changes-approved`'s `atEnd`; the store's
  topic registration. Verify: the event-schema tests check a recorded tool run and pause against the schemas.
- [ ] 3.3 Projections: `RunView` reads the tool form, the pause and resume; `changes()` is `None` for a tool run; the
  run state `waiting` (D8 risk); the summary's tool form, `pause` and `output`. Tests: client-protocol's summary
  scenarios, the run schema's `oneOf` refusals, and runs' "A paused run" state.
- [ ] 3.4 Client protocol: `run.schema.json` (state `waiting`, tool form, `pause`, `output`), `status-result` (a
  performance's `cue`), `perform-update` (`Started` with a tool, `Paused`), rehearsal's tool step, `resume-request`
  and `resume-result`, the new error codes, and the Python message types. Verify: the messages-against-schemas tests.

## 4. Running tool steps and pausing

- [ ] 4.1 Plan tool steps (`plan.py`) and run them in `_drive` (`_run_tool_step`, D7): start, the tool, then a pause
  (stop) or an end (go on); `decide_step_end` and `decide_advance` for a step with no changes (D5). Tests: flows'
  "A flow that pauses", "A flow of tools alone", "A tool step's end lets the flow go on", pauses' "Perform exits 4 at a
  pause" (exit code and messages), "A pause is recorded with its cue".
- [ ] 4.4 The landing at the flow's end (D13): a step's gate at its end before the next step; approving the last actor
  step before tool steps records `atEnd` and goes on; when the last step ends, troupe checks the work again and
  accepts it on the landing step's run, or passes a conflict to `director` with a cue there. Tests: flows' "A gate
  before a tool step", "A landing after a wait", "Approving the last actor step before tool steps…" and "The landing
  checks the work again…" scenarios, and tools' pass-through ("Building on the work across a wait").
- [ ] 4.2 Briefs and history for a tool step (D12). Tests: tools' "A tool step's output is its brief" scenarios and
  flows' "The step after a tool" and "A tool step's history".
- [ ] 4.3 Rehearsing a flow with tool steps. Test: tools' "Rehearsing a flow shows its tool steps".

## 5. The decider and resume

- [ ] 5.1 Flow decider: phase `paused`, `_holding` walking past a paused run and tool runs, `Resume` (due, `--now`,
  not due, not paused), the paused refusals of approve, reject and accept, discard while paused (the work, the paused
  run `cancelled`, the performance `rejected`, D8), and the landing's cue as a phase approve and reject act on (D13).
  Tests: decider unit tests for each row, pauses' "Resume is decided by the flow's decider" and "Discarding a paused
  performance…" scenarios, and flows' "Waiting at the landing".
- [ ] 5.2 `core/runs/resume.py` reusing the carry-on (D9): claim, decide again, record the resume batch, drive the
  rest with config at the start, Ctrl-C before recording, rehearsal, home and driven checks. Tests: pauses' resume
  scenarios, including a second wait, config edited while waiting, and Ctrl-C.
- [ ] 5.3 The CLI's `troupe resume` (`--now`, `--reason`, `--rehearse`), its usage error for `--now` without
  `--reason`, and exit codes (D11). Tests: CLI tests for each, run through the parser and dispatcher.

## 6. Status and logs

- [ ] 6.1 Status: a waiting performance's cue (`waiting until` / `due since`, today or with a date) and a tool run's
  line (D11). Tests: pauses' status scenarios on fixed clocks, and `--json`.
- [ ] 6.2 Logs: a tool run's pause and resume. Test: pauses' "Logs of a wait cut short".

## 7. Docs

- [ ] 7.1 `docs/the-company/flows.md`, `docs/stagecraft/build-a-flow.md` (tool steps, `wait`, pausing and
  resuming), the glossary (cue, waiting, tool), the CLI reference (`resume`) and the events reference
  (regenerated where generated). Verify: the docs check passes, the CLI page's examples run, and the glossary
  check names waiting when its row is missing.

## 8. Integration

- [ ] 8.1 An end-to-end test: a flow writer (scripted), wait 10m, reviewer: perform exits 4; resume before due is
  refused; resume `--now` runs reviewer and lands both steps' work. Verify: it passes, and the full
  `uv run scripts/check.py` passes (slot from COORDINATOR).

## Workflow follow-up

- Draft PR closing #647; act on Claude's review; mark ready once clean.
- Archive the change on the branch before merging; infrastructure PR adding `tools` and `pauses` Purposes to
  `oob/troupe-spec-purposes.json`, merged after this one.
- After merge: comment on #647 with the PR and the archived change; card to Done.
