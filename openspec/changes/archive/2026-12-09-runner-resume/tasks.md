# Tasks

## 1. Value types and the tool contract

- [x] 1.1 `value.schema.json`: `declarationDatetime` gains `offset: {const: "required"}`. In the SDK, `DateTime`
  reads `offset` and refuses a datetime given without one, naming the field and `_OFFSET_FIX` (design D2).
  - Tests: value-types' "A datetime declaration can require an offset" scenarios, the schema refusing
    `offset: optional`, and the SDK's declaration-reader test against the schema.
- [x] 1.2 `tool/declaration.schema.json` gains `midStep: {inputs}`, allowed only with `pauses: true`. `wait.json` and
  `wait-until.json` get their `midStep` inputs, and `ask.json` none. The registry exposes `mid_step(name)` (D2).
  - Tests: tools' "A declaration says whether a tool can be called mid-step" scenarios, and the declaration files
    validating against the schema.

## 2. The runner contract and the SDK

- [x] 2.1 Protocol schemas: the `resume` capability (`initialize`), `pausing` and `resume` (`run-start`), and the
  `paused` result with `pause` (`run-event`). Also the protocol README rows (D4). The protocol's CHANGELOG comes from the commits, by release-please.
  - Tests: runner-protocol's schema scenarios (a paused result with a reason, an ok result with a pause, an unknown
    capability), in the protocol strictness tests.
- [x] 2.2 SDK `runner.py` types for 2.1, with their checks and the schema cross-check (D5).
  - Tests: plugin-sdk's "The SDK's types carry the resume contract" scenarios, and the types-against-schemas test.
- [x] 2.3 SDK `tools.py`: `Tools.for_run_start` with pausing tools, input schemas made from declared inputs, parsing a
  call with `values.parse`, and `PauseStep`. Also `PendingPause` (one pausing call per turn) and `offered_names()`
  (D5).
  - Tests: runner-tools' "A pausing tool's call is checked before it pauses" and "A pausing call pauses after the rest
    of its turn", and plugin-sdk's "The SDK's tools take the pausing tools from run start".
  - A hypothesis test that an agent's `wait`/`wait-until` input and the same value in a flow step's `with` parse
    alike, apart from `offset: required`.
- [x] 2.4 SDK `conversation.py` (envelope, atomic write, read refusing another runner or format) and
  `ResumedNumbering` with the resumed call's `tool_result` (D5).
  - Tests: plugin-sdk's "The SDK writes and reads a runner's conversation file" and "The SDK builds a resumed run's
    first events".
  - A test that an interrupted write leaves no file.

## 3. Core's runner host

- [x] 3.1 `host.py`: offer `resume`; send `pausing` and the state directory when a request has pausing tools; check
  the answer (`runner.cannot-resume`, before `run/start`); accept the `paused` result with D4's violations; read,
  mask and store the conversation; keep the scratch directory when told to; start a resumed run from `resume.seq`
  with the pending `tool_result`; use the reduced `run_timeout` (D4, D7, D9).
  - Tests: host tests with the scripted runner covering each violation, a runner that drops `resume`, the
    conversation stored masked, the timeout of a resumed part, and the scratch directory kept.
  - `error/runner.schema.json` gains `runner.cannot-resume`.
- [x] 3.2 `interim.Runner.resumes`, with a test that runs each installed runner's handshake and holds the table to its
  answer (D1).
- [x] 3.3 `conformance.py`: the resume checks for a runner that accepts `resume`. `contributing/runners.md` says how to
  drive them (D13).
  - Verify: the conformance integration test passes for the scripted runner with resume options.

## 4. Config: the tools list

- [x] 4.1 `config/actor.schema.json` and `config/flow.schema.json`'s actor step gain `tools`. `mid_step_problems` is
  called from the actor and flow checks, and a tool step with `tools` is refused by its shape check. The generated
  config types are updated (D3).
  - Tests: actors' "An actor lists the pausing tools…" and "…is checked when it's set" scenarios, and flows' "An actor
    step can list…" and "Flow steps use every tool…" scenarios, through `troupe config set`.
- [x] 4.2 `_What.tools`, a step's list replacing the actor's in `plan_steps`, and the planning check
  `actor.cannot-pause` (in a new `error/actor.schema.json`) for perform and `--rehearse` (D3, D12).
  - Tests: actors' "An actor offered tools runs on a runner that can resume" scenarios.

## 5. Recording a mid-step pause

- [x] 5.1 Events and the aggregate:
  - `run-paused.schema.json`'s actor form (`call`, `conversation`, `part`, `workspace`);
  - the aggregate allowing an actor's run any number of pauses, one at a time, and refusing its end while paused;
  - `RunView.pauses`, and totals across parts (usage, cost, turns, active duration) (D8, D9).
  - Tests: pauses' "A paused run records its pause and its resume" scenarios, at aggregate level, and the
    event-schema tests.
- [x] 5.2 `_run_step` split into `_run_part`. At a `paused` result:
  - compute the cue with `running.start` on the mid-step inputs;
  - record the pause through the recorder, after the drained events, with `part` and the worktree's trees;
  - stop with exit 4, or record the resume by troupe and run the next part when it's already due (D8, D10).
  - Tests, with the scripted runner: pauses' "A mid-step wait recorded", "Performing an actor that waits mid-step",
    "What tester's pause holds", "A malformed call doesn't pause", "A mid-step pause already due…" and tools' "A
    mid-step wait is due from when it's called".
- [x] 5.3 `perform-update`'s `Paused.actor`, and the CLI's stderr line and closing text for a mid-step pause.
  - Verify: the end-to-end test asserts the exact stderr line.

## 6. Carrying an actor's run on

- [x] 6.1 The flow decider: `_resume` for an actor's run emits `Run.Resumed` and `Continue("re-enter")` with the
  tool's output. Discard of a waiting actor run ends it with the runner end `cancelled` (D10, D12).
  - Tests: decider tests for due, not due, `--now`, and discard while waiting.
- [x] 6.2 `carry_on_paused`'s re-entry, `_reenter_step`:
  - plan the step from config at the start;
  - D11's checks and `run.cannot-carry-on` (`error/run.schema.json`), with `vcs.has_tree` on the VCS port, in both VCS
    adapters;
  - rebuild the `Worktree` from the recorded trees, take a fresh shared-state snapshot, and run the audit as D10
    says;
  - write the conversation into a state directory, remake the scratch directory with `run.scratch-lost`;
  - run the part with the reduced limits, then end the run, record its gate and drive the rest (D10, D11).
  - Tests, with the scripted runner: pauses' "Resume carries an agent's run on as the same run", "Time paused doesn't
    count…", "A waiting run keeps its workspace…", "A resumed run's changes and audit cover the whole run", "Resume
    refuses what it can't carry on" and "An agent that waits twice", plus a flow whose later step runs after the
    resumed step's gate.
- [x] 6.3 Discarding while an actor run waits removes its worktree and scratch directory.
  - Tests: pauses' "Discarding a run waiting mid-step removes its work".
- [x] 6.4 Outputs count only from the run's end (D14): `Run.Paused`'s part result leaves out `outputs`, and the SDK's
  resumed part starts with none set.
  - Tests: pauses' "Outputs set before a pause aren't kept" and "Outputs set after the resume are kept", with the
    scripted runner.

## 7. Status, logs and protocol shapes for clients

- [x] 7.1 `client/run.schema.json` (an actor run's `pause` and `call`), `client/status-result.schema.json` (the cue's
  `actor`), `queries._open_state`, and `render_performance_line` and `cue_said` for `<actor> called <tool>` (D12).
  - Tests: pauses' "A mid-step wait shown" in the CLI rendering and JSON tests.
- [x] 7.2 Logs render each pause and resume among the run's events (as `run-paused` and `run-resumed` log entries),
  and a paused run's summary lists each part's transcript and stderr under `part 1 of 2` … in `troupe status <run>`
  and logs' closing lines (D9, D12; owner, 2026-12-09: no `--transcript` flag).
  - Tests: pauses' "Logs of a mid-step wait", client-protocol's "A log with a mid-step pause", and a resumed run's
    parts in status and logs.

## 8. troupe's runners

- [x] 8.1 Scripted runner: accepts `resume`; pauses on a pausing `tool` step and writes `{"next": …}`; resumes from it;
  checks `resumed`. Its options schema allows `resumed` on a tool step (D6).
  - Tests: scripted-runner's "A script can pause…" and "A script can check the result…" scenarios.
- [x] 8.2 Ollama runner: offers pausing tools, pauses after the answer's other calls, writes and reads its
  conversation, and counts `maxTurns` across parts (D6).
  - Tests: ollama-runner's three new requirements' scenarios. The request after a resume is byte-for-byte the one it
    would have sent without pausing. They run against the fake Ollama, as the conversation's other tests do: a
    recorded fixture of a model calling `wait` needs a live model, so none was recorded.
- [x] 8.3 OpenAI runner: as 8.2, and `maxTotalTokens` counts tokens across parts as `maxTurns` counts requests (D6).
  - Tests: openai-runner's new scenarios, against the fake endpoint, as 8.2's run against the fake Ollama.
- [x] 8.4 Anthropic runner: as 8.3, with the pending `tool_result` block placed at its position in the turn's user
  message (D6).
  - Tests: anthropic-runner's new scenarios, plus a turn with a `Read` beside the `wait`.
- [x] 8.5 mistral.rs runner: as 8.2, with its `counts`. The paused call's `tool_result` goes straight after `init`,
  before the model loads.
  - Tests: mistralrs-runner's new scenarios, against the engine stand-in.
- [x] 8.6 Claude Code runner: unchanged, with a test that its handshake names no `resume`.
  - Tests: claude-code-runner's "doesn't accept resume yet".

## 9. Docs

- [x] 9.1 User docs:
  - `docs/stagecraft/cast-an-actor.md` (`tools`) and `build-a-flow.md` (a step's `tools`);
  - the runner contract reference and the runner guide (`contributing/runners.md`): `resume`, `pausing`, the paused
    result, the conversation file;
  - `docs/prompt-book/cli.md` (resume and status for a mid-step pause) and `docs/prompt-book/events.md` (the actor
    form of `Run.Paused`).
  - Verify: the docs checks in `scripts/check.py`, which regenerate the reference pages and check links and the CLI
    page's examples.

## 10. Integration

- [x] 10.1 #653's own example end to end with the scripted runner:
  - tester, `tools: [wait]`, calls `wait(for: "15m")` halfway;
  - `perform` exits 4;
  - `troupe resume` before 15 minutes is refused, naming the time and `--now`;
  - after the time (through the test clock), the same run carries on, gets the wait's result, and finishes.
  - Verify: the test passes, and the run's stream shows one start, a pause, a resume and one end.
  - Done in `test_mid_step_end_to_end.py`, in process with a clock the test moves on, which the command line can't;
    perform's exit 4 on the command line is in `test_mid_step_pause.py`, and the refusal's wording in
    `test_mid_step_resume.py`.
- [x] 10.2 The full `uv run scripts/check.py`, through the orchestrator's slot, passes.

## Workflow follow-up

- Open the draft PR (`Closes #653`), act on Claude's review, mark it ready, then archive on the branch before merging.
- After the merge, comment on #653 with the PR and the archived change, and check its card says Done. #707 stays
  open.
