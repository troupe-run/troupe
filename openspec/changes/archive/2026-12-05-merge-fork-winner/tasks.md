# Tasks

## 1. Reproduce first

- [x] 1.1 Add an integration test in `tests/integration/test_flows_home.py` that waits a one-step gated flow at its
  gate, approves it on one branch and rejects it on another with a real git merge, and asserts status and logs show
  the run's changes `forked` with an `accepted` (the approve landed the work) and a `rejected` end (each with branch
  and file), the `run.forked`
  notice, and diff reporting `forked`. Verify: it fails on `main` (the run reads `rejected`), and the failure is
  recorded in the commit message.
- [x] 1.2 In the same file, a test that approve, reject, accept and discard naming the forked run, and naming its
  performance, are refused with `performance.split`, record nothing (the event count is unchanged), and no message
  mentions a settling event. Verify: it runs, and passes or fails on `main` for the stated reason.

## 2. Protocol

- [x] 2.1 `client/run.schema.json`: `changes.state` gains `forked`; a `runEnd` def (`state`, `at`, `branch`, `file`);
  `changes.ends` (two or more) required exactly when the state is `forked`, which has no `settledAt`, `files`,
  `worktree` or `cue`; descriptions updated. Regenerate the client messages if they're generated, else update
  `core/client/messages.py`. Verify: the protocol and schema tests pass.
- [x] 2.2 `notice.schema.json` and `core/notices.py`: `run.forked` with details `{run, performance, ends}`. Verify:
  the notice catalogue tests pass.

## 3. Reading a forked run

- [x] 3.1 `core/runs/projections.py`: a `RunView` with ends reads `changes()` as `forked` with `ends` (design D1).
  Verify: a unit test gives a folded run two agreeing ends and checks it reads `forked`, in the protocol's shape
  (agreeing ends can't come from a real merge of the same decision, which is one event).
- [x] 3.2 `core/runs/forks.py`: read each forked run stream's ends from its heads (design D2), attached in
  `queries.read_runs` and logs' single-run read. Verify: 1.1's status and logs assertions pass.
- [x] 3.3 Status's `run.forked` notice (design D3), with the performance's fix. Verify: 1.1's notice assertion passes,
  and a unit test checks its problem names every end.
- [x] 3.4 `cli/render.py`: a forked run's changes line says it forked and lists each end with its branch. Verify: a
  render unit test.

## 4. Honest commands

- [x] 4.1 Reword `flow._forked_refusal`'s fix (design D4). Verify: the existing split-discard refusal test checks the
  new wording.
- [x] 4.2 Loads in troupe's words (design D5): `load_stream`, used by `handling.plan_for` and `handling.record`, and
  `load_run`, used by `recording._Recorder._end`. Verify: a store-layer test forks a run stream and checks `plan_for`'s
  refusal names the run and doesn't mention a settling event.
- [x] 4.3 1.2 passes, and diff of the forked run is allowed and reports `forked`.

## 5. Docs and checks

- [x] 5.1 contributing/event-store.md (how a forked run reads), contributing/runs.md (`run.forked`, the `forked`
  state), docs/the-company/flows.md (the state, for people). Verify: `uv run scripts/check.py` passes its docs checks.
- [x] 5.2 The split tests (`test_flows_home*.py`, `test_flows_matrix*.py`, `test_flow_one_line_property.py`,
  `test_flow_decider_unit.py`) pass, with only the forked-refusal wording assertion in `test_flow_decider_unit.py`
  and a comment in `test_flow_one_line_property.py` changed, and `uv run scripts/check.py` passes in full.

## Workflow follow-up

- Draft PR closing #572; act on Claude's review of the last push; mark ready once clean.
- `/openspec-archive-change` on the branch before merging; the owner merges.
- After the merge: comment on #572 with the PR and the archived change, and check its card says Done.
