# Tasks: step-loops

## 0. Base

- [ ] 0.1 Rebase onto S5 (`remove-gates`) once it merges, keeping a safety copy of uncommitted work first; re-read
  `flow_turns.decide_landing`, `path_approvals` and the flows spec as S5 left them, and update this change's deltas and
  design where S5 moved what they cite.
  Verify: `openspec validate step-loops --strict` passes, and the flow suites pass on the rebased branch.

## 1. Protocol

- [ ] 1.1 Schemas (D10): `config/flow` (`visits` on every step kind, integer from 1); `events/performance-started`
  (each step's `visits {limit, source}`, required); `events/run-exited` (`visitLimit {step, visit, limit, chose}`,
  present exactly with reason `visit-limit`); `performance/step` (`visit`, required); `client/` progress `started`
  (`visit`), the rehearsed step (`visits`), status and logs run summaries (`visit`, `visitLimit`). Regenerate packaged
  copies and generated models.
  Verify: strict protocol tests and drift checks pass; schema tests take `visits: 1`, refuse `0`, `-1`, `1.5` and a
  string, and refuse `visitLimit` with another reason.

## 2. Settings

- [ ] 2.1 `step_visits` (D1): `defaults.STEP_VISITS = 10`, `settings.read_step_visits(env)` with its source.
  Verify: unit tests for every scenario of the settings delta, and a hypothesis property that any decimal whole
  number from 1 reads as itself with source `env` and anything else is `settings.invalid-value`.

## 3. Config

- [ ] 3.1 Cycles allowed, with a way out (D4): `graph_problems` stops refusing cycles; `flow_graph.trapped` refuses a
  loop no exit but `failed` and `timeout` leaves, at the edge that closes it, every loop edge in `related`.
  Verify: unit tests for every scenario of "Every step is reached from start, and no step reaches itself", the merge
  one as an integration test; a hypothesis property that for any flow, `trapped` is empty exactly when every reached
  step can reach an end by exits other than `failed` and `timeout` (checked by brute force).
- [ ] 3.2 A step's `visits` refused when not a whole number from 1, naming its path.
  Verify: unit test for "A step's visits of 0".
- [ ] 3.3 References (D5): the config check unchanged on loops.
  Verify: unit test for "Inside the loop, a step after it is still refused".

## 4. Visits and limits

- [ ] 4.1 `visits.visit_of` (D6), and `Earlier.visit` in `step.json`.
  Verify: unit tests for "A step's read-back names its visit" scenarios.
- [ ] 4.2 `plan.visit_limit` and `Routes.limits` (D1, D7): resolved once per step, recorded in `Performance.Started`,
  read back by `Routes.of_recorded`; the rehearsal shows each step's limit and source.
  Verify: unit tests for every row of D1's table; integration tests for "The default", "A step tightens it", "The
  environment is lower than the step" and "The limit stays the start's".
- [ ] 4.3 `visit_limits.limited` (D2, D3) as the one decider, used by the aggregate's `exit`; `recording._end` and
  `perform._carry_out` read the recorded exit instead of recomputing it.
  Verify: unit tests for `limited` (not at the limit, at it, `failed` routed on, `failed` past its limit too); a test
  that the aggregate refuses a recorded exit that disagrees with `limited`.

## 5. The drive

- [ ] 5.1 The drive runs a step again as a new visit (D7): `had` kept and passed to the end's batch; a tool step's
  later visit planned when carrying on from its paused run; every earlier run in the history.
  Verify: integration tests on the scripted runner for "Sent back to the writer", "Round the loop and out", "A second
  visit's folder", "Ten amends", "A failed exit routed on", "A failed exit routed past its limit too"; carrying on a
  looping flow through an ask answer and through resume, each hitting the limit.
- [ ] 5.2 Readers by step id move to "the latest run of the step before seq N" (`carry_on`, `resume`, `queries`,
  `projections`).
  Verify: the flow, pause and question suites pass; a looping flow paused at its second visit resumes at that visit.
- [ ] 5.3 The flow model (`flowmodel`) gains looping flows and visit limits.
  Verify: the hypothesis model checks that recorded runs follow the routes, no step passes its limit, and every
  stop is recorded as D2 says.

## 6. What's shown

- [ ] 6.1 Perform's progress line with `(visit n)`, and the visit-limit line on standard error (D2, D6).
  Verify: CLI tests for "Progress round a loop" and "Said on standard error".
- [ ] 6.2 Status and logs name `write (visit 2)` and the visit-limit exit.
  Verify: CLI tests for "Status names the visit", and logs of a stopped loop.
- [ ] 6.3 The landing's approvals carry each visit (D8).
  Verify: integration test for "Amended once, then approved".
- [ ] 6.4 References read the latest visit (D5).
  Verify: integration test for "Published after two drafts", performed and resumed.

## 7. Old records

- [ ] 7.1 `old_records.is_old` takes a `Performance.Started` step with no `visits` as old (D9).
  Verify: tests that an ended one shows in status and logs as recorded by an older troupe, and an open one is refused
  by answer, resume and accept with `performance.recorded-before`, while `troupe discard` settles it.

## 8. Docs

- [ ] 8.1 Flows concept page, glossary (*visit*, *exit*), and `docs/stagecraft/loop-until-approved.md` (D11).
  Verify: the docs checks pass (front matter, links, CLI examples run as written), and the page's commands run on the
  scripted runner as shown.
- [ ] 8.2 Regenerate the generated reference (config schema, events, settings).
  Verify: the generated-reference drift checks pass.

## 9. Check

- [ ] 9.1 Full check, with the slot.
  Verify: `uv run scripts/check.py` passes.

## Workflow follow-up

- Archive in the last implementation commit once review is clean; mark the PR ready.
- If spec Purposes change: none expected (no spec added or removed).
