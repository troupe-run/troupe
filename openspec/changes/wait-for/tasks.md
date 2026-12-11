# Tasks

## 1. What must stay the same, held before anything changes

- [x] 1.1 Capture, on main's code, the recorded batches of a flow `wait 0s → wait 10m (resume --now) → wait-until →
  ask (answered)`
  with the clock, ids and actor pinned, as a fixture; a test compares each event's topic, payload and lineage roles
  field by field (design, must-stay 1).
  - Verify: passes on main before any change, committed first.
- [x] 1.2 Capture run start's `pausing` JSON for `ask` and the SDK's error text for malformed asks (`wait` and
  `wait-until` are held by `test_mid_step_wait_unchanged.py`), and an already-due mid-step wait's pause, troupe resume and next part's `CallResult` (must-stay 2).
  - Verify: passes on main before any change.
- [x] 1.3 An enumerated corpus (268 configs: every step and every pair of 22 step variants over `wait`, `wait-until`,
  `ask`, an unknown tool and actor steps' `tools`, plus actors' `tools` lists and theatre question limits) compares
  config's problems with a fixture captured on main, normalising only the phrases that list the tools a step or an
  agent can use (must-stay 3). Exhaustive over its variants rather than sampled, so it's a fixed list, not hypothesis.
  - Verify: passes on main before any change.
- [x] 1.4 A test whose session's source checker raises if called, driving a wait's resume, a question's answer and
  resume, and status/logs of each (must-stay 7).
  - Verify: `test_no_source_asked_unit.py`; `resumetesting.Theatre`'s default checker also fails if asked, so every
    resume unit test holds it.

## 2. Checking a source from a performance

- [x] 2.1 `core/sources/observe.py`: `Asked`, `Observation` (from the SDK's `CheckResult`, as recorded data),
  `CheckFailed` with its class (subject or operational), and the default checker: resolve the source from config at
  the performance's start, its credential, the subject (`repo`, or `remote` from `default_remote`), then
  `sources.host.check` (design D2).
  - Verify: unit tests for each `TroupeError` code's class; the subject built with and without `repo`; no `origin`
    is the subject class.
- [x] 2.2 `Session.sources` (default: the real checker) and a `FakeSource` test helper with a scripted pull request
  (state per check, events, errors); `scripts/no_github_pytest.py`, a pytest plugin that fails any test whose source
  check targets an endpoint off this machine.
  - Verify: the helper's own tests; 1.4 passes.
- [x] 2.3 An integration test: the default checker against `troupe-source-github` and #656's GraphQL stand-in
  (endpoint and token by environment), reached and not-yet.
  - Verify: passes with no network beyond loopback.

## 3. The tool: declaration, cue, start, output

- [x] 3.1 `core/tools/wait-for.json` (design D1, with `midStep`); `NAMES` unchanged, `available()` and `mid_step()`
  now include it; `wait_for.problems` refuses a source troupe doesn't know at set (D1). Update the refusal wording
  tests that list available tools.
  - Verify: tools' "There are four tool names, all available", "wait-for is declared…", "wait-for mid-step";
    actors' tools-list scenarios; wait-for spec's set-time refusals (unknown source, transition, `pr: 12.5`).
- [x] 3.2 `cues.EventCue` and `read_cue`; `run-paused.schema.json`'s event cue; `core/tools/wait_for.py`: `start`
  from the observation (design D3's table), `output`, transition phrases.
  - Verify: unit tests for each row of D3's table, each transition's output, `blocked` with reasons and no `by`.
- [x] 3.3 `running.observes` and `running.observe`; `ToolContext.observed`; `tool_runs.run_tool_step` observes after
  resolving references and before `start` (design D3).
  - Verify: a flow step for an already-merged PR ends at once and the next step starts; an open one pauses and perform
    exits 4 with the line in D10.

## 4. Recording observations

- [x] 4.1 `events/run-observed.schema.json`; the topic declared; `gates.source_actor(name)` (`<source>@<host>`);
  the aggregate's `observe()`, `pause()` on an event cue, `resume()` only after a reached observation, the failed
  end after `wait-for.timed-out` (design D4, D5).
  - Verify: pauses' "A paused run records…" scenarios, old and new; the event validates by topic; the lineage's actor
    is `system` `github@<host>` inside the person's change.
- [x] 4.2 A step's start records its observation before its pause or end, by the source's command (a batch of its
  own, since its lineage's actor differs from troupe's).
  - Verify: wait-for spec's "What troupe sees is recorded…" scenarios at a step's start.

## 5. Resume

- [x] 5.1 `Resume.observed`; `resume.py` observes an event cue before deciding (with `last` from the latest
  observation), and `--rehearse` observes and records nothing; `flow_paused._resume` on an event cue: `--now`
  refused (`performance.cannot-cut-short`), a failed check refused with its error, reached carries on (tool:
  `end_tool`, `carry-on`; agent: `re-enter`), not-yet records the observation and is refused
  (`performance.still-waiting`) (design D8).
  - Verify: wait-for spec's resume scenarios; pauses' "--now on a wait-for"; the error codes validate against the
    error schemas.
- [x] 5.2 The time limit: flow schema's `timeout`/`onTimeout` on a wait-for step, `recommendation` refused; the layers
  as the owner decided (question 2: a `waitFor` group on the theatre and on an actor, design D9); the limit in the
  cue; past the deadline: observation,
  `wait-for.timed-out`, failed step and performance; reached after the deadline carries on.
  - Verify: wait-for spec's time-limit scenarios, an agent's run failing with its changes kept for accept.
- [x] 5.3 Discard while waiting on an event: as any pause, no source asked.
  - Verify: wait-for spec's discard scenario with a checker that raises if called.

## 6. Mid-step

- [x] 6.1 `parts.record_pause` observes before `mid_step_pause`; reached: pause by the agent, observation, troupe's
  resume, next part with the output; not-yet: observation then pause, perform exits 4; subject error: pause, troupe's
  resume with the reason, next part with `CallResult(is_error=True)` (`MidStepPause.error`); operational: pause and
  `wait-for.not-checked` (design D7, D11).
  - Verify: wait-for spec's mid-step scenarios with the scripted runner; an unknown source mid-step is an error
    result naming github (D7).
- [x] 6.2 The scripted runner's `tool` step can call `wait-for` and check `resumed` fields or an expected error.
  - Verify: the scripted runner's tests.
- [x] 6.3 `wait-for` through the Claude Code runner's stand-in (#655's hook), paused and carried on.
  - Verify: an integration test with the stand-in, as mid-step ask has.

## 7. Errors at a step's start

- [x] 7.1 Subject errors fail a flow step with `wait-for.no-such-pr`; operational errors pause with
  `wait-for.not-checked`; both notices in the catalogue, masked (design D7).
  - Verify: wait-for spec's "A pull request that isn't there…" and "A source that can't be checked…" scenarios; a
    test that the credential appears in no recorded event or notice.

## 8. Showing it: status, logs, briefs

- [x] 8.1 Status: the event cue's summary with `last` and `limit`; the CLI line, `not checked yet`, the limit's
  wording; mid-step form; `status-result` and `run` schemas (design D10).
  - Verify: wait-for spec's status scenarios, with a checker that raises if called.
- [x] 8.2 Logs: `loggedObservation` in `client/run`, `logs-result`, `logs-update`; rendering among the run's events;
  a tool's run's observations from its summary.
  - Verify: wait-for spec's "Logs of a wait-for".
- [x] 8.3 The brief: `ToolBrief.said` for wait-for (design D6); `output.json`.
  - Verify: wait-for spec's "The step after a merge" and "Blocked".

## 9. The issue's example, end to end

- [x] 9.1 writer (scripted) sets `Output("pr", 12)`; step 2 is `wait-for` `{source: github, pr: {step: write,
  output: pr}, transition: merged}`; step 3 reads its brief. `perform` exits 4; resume while open is refused with
  "still waiting for PR #12 to merge (open, checked 10:42 UTC)"; the fake source then has ada merge PR 12 at 10:31; `troupe
  resume` carries on and step 3's direction holds "PR #12 merged by ada at 10:31"; logs show each observation by
  `github@<host>`.
  - Verify: the test passes with the fake source, and again with the real GitHub source against the stand-in.

## 10. Docs

- [x] 10.1 build-a-flow "Wait for a pull request"; cli.md (status line, resume refusal, `--now` refused);
  events.md (`Run.Observed`, regenerated); glossary (`system` observations, `wait-for`); lineage.md's observing
  bullet; sources.md (what calls a source) (design D12).
  - Verify: the docs checks in `scripts/check.py` (links, generated pages, CLI examples).

## 11. Integration

- [x] 11.1 `uv run scripts/check.py` passes (with the coordinator's slot); review the diff against design's
  must-stay list; `pgrep` shows no stray processes.
  - Verify: the check's output.

## Workflow follow-up

- Draft PR closing #657; act on Claude's review; mark ready; `/openspec-archive-change` before merge.
- troupe-run/infrastructure: add the `wait-for` Purpose to `oob/troupe-spec-purposes.json` after merge.
