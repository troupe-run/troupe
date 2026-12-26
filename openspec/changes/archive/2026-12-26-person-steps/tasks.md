# Tasks: person-steps

Group 1 is built on main as it is. Groups 2 on need S8 (#910) on main: before starting them, rebase onto it (safety
copy first) and re-run group 1's suites. Where a task reads a step's visit, it uses `person_steps.visit_of`, which
gives S4's `StepPosition.visit` (#931).

## 1. The VCS port

- [x] 1.1 Port operations (D11): `add_branch_worktree`, `uncommitted_in`, `commit_worktree`,
  `resolve_commit`, `descends`, `commits_since`, `capture_commits`, `branch_tip` and `delete_branch` (`BranchKept`) on
  `core/vcs.py`'s port, with docstrings; `troupe-vcs-files` refuses each with `vcs.worktrees-unsupported`. Verify: unit
  tests that the files adapter refuses each, naming the adapter.
- [x] 1.2 The git adapter (D11, D12): each operation in `troupe_vcs_git/branches.py`, bounded by the worktree timeouts;
  `add_branch_worktree` refused, changing nothing, when the branch exists; `commit_worktree` a plain `git commit` as the
  person (their identity, signing and hooks, with their whole environment but the repository location, D12), making none
  when nothing differs, and no pause for hooks an agent changed (D12, owner 2026-12-25); `capture_commits`
  with the capture's diff options and `.troupe/` left out; `delete_branch` with `git update-ref -d <ref> <expected>`
  after checking `git worktree list --porcelain`. Verify: `test_git_branches.py` against real git for every `vcs`
  scenario of this change (a branch added and nothing else, the person's identity, their hooks run and a failing one
  refusing, their signing applying, their whole environment but the repository location, a changed tracked hook run
  as changed and an unchanged one run, nothing to commit, descent and the count, a moved branch kept, a checked-out branch kept
  naming the worktree, a missing branch nothing to delete), passing on macOS; Linux and Windows CI is a workflow
  follow-up, since CI runs once the PR is marked ready.

## 2. Protocol

- [x] 2.1 Schemas (D9, D10, D16, D17): `events/run-started` gains the third shape "A person's step" (`person: {role}`,
  `direction`, `workspace` with `branch`, no `actor`, `runner_requested`, `stage`, `effect_check`, `limits` or `tool`);
  `run-paused`'s `stepCue` (`kind: step`, `role`, `until?`); `run-worktree-made`'s `base`; `performance-started`'s step:
  `actor` requires `role`, `role` alone means people (D8); `client/` the done request and result, status's waiting item
  kind `step`, the run summary's person fields; the new error and notice codes in `docs/prompt-book/error-codes.md` and
  `notice-codes.md`; packaged copies and generated models regenerated; the protocol CHANGELOG's minor bump is
  release-please's, at the release. Verify: the strict protocol tests and the packaged-copy and model drift checks pass,
  and schema tests refuse a person step's start with an `actor` or `effect_check`, and a `stepCue` with no role.

## 3. Config

- [x] 3.1 The role table (D2): `agent_roles.holder_problems`' "0 agents" row becomes the person step rows: people hold
  it, none; nobody with people configured, the "nobody holds" problem on the first step's `performer`, relating the
  other steps, the role, every actor's and every person's `roles`; no people configured, none.
  `agent_roles.performed_by`. The `roles` delta becomes a MODIFIED of S8's requirements. Verify: unit tests for every
  `roles` scenario of this change and S8's table rows; an integration test that `troupe config set
  people.sam.roles='[]'` is refused naming the step, and that handing the role over in one change is taken; a merge test
  that the two-branch case conflicts; the hypothesis property of S8 extended so a step's role is accepted exactly when
  the table says.

## 4. Planning and starting a person step

- [x] 4.1 The plan (D8): `_PersonStepPlan`, `plan_steps` giving it for a people's role, `recorded()` with `role` and no
  `actor`, `Routes.role` from it; the rehearsal's step lines. Verify: unit tests that a people's role plans a person
  step with its exits and timeout, and the `flows` rehearsal scenario through the CLI.
- [x] 4.2 The run (D9, D13, D14): `runs/person_steps.run_person_step` from `_drive`: start, the branch and worktree
  through the port with the work so far committed, `Run.WorktreeMade` with `base`, the history files, `Run.Paused` with
  the `stepCue`; changed hooks (D12) pause for nothing and run as changed on the commit; a failure before the pause ends it
  `could-not-start`, removing the worktree and branch, and says a passphrase prompt can't be answered when signing
  doesn't finish; perform exits 4 with D7's lines. The shared-state comparison and the branch name follow D13 and D14.
  Verify: integration tests for every `person-steps` scenario under "troupe prepares a person step's branch and
  worktree" and "A person step waits for the person" (the branch's one commit holding the earlier step's change, a first
  step at `HEAD`, preparing that fails leaving no branch, a changed hook run as changed with no pause, and refusing
  the commit), and the `run-workspaces` "Where the person works" scenario.

## 5. Doing the step

- [x] 5.1 The decider (D1, D2, D10): `flow.Done`, its refusals (`step.not-waiting`, `step.already-done`,
  `step.not-held`, `step.not-a-person`, `step.exit-needed`, `step.no-such-exit`) and its batch (`Run.Ended`,
  `Run.Exited` with the person's lineage, role and `holder`), then the route. Verify: decider unit tests for each
  refusal and for holder true, false and no people configured; a hypothesis property over flows with person and agent
  steps and random exits that the runs recorded follow the routes and each person step's `Run.Exited` names its doer.
  Done: the refusals and the holder cases are tested through the core's `done` against a real theatre
  (`test_person_steps_integration.py`), as the decider needs the run's view; the property is
  `test_person_steps_property.py`.
- [x] 5.2 The commit (D3): resolving, descent, the moved-branch and uncommitted checks, the capture of base..commit into
  the artifact store, the `step.uncommitted-left-out` notice; the decision under the claim re-reads the tip. Verify:
  integration tests against git for every scenario under "A commit must descend from the step's start", "Without
  --commit, the step changed nothing" and "Uncommitted changes are left out".
- [x] 5.3 `troupe done` (D6, D16): the core command through `carry_on_paused`, the client request, the CLI parser
  (`--commit`, `--exit`, `--message` required, `--override`, `--rehearse`), rendering and exit codes; the rehearsal's
  lines. Verify: CLI integration tests for every scenario under "troupe done finishes a person step", "The first
  holder's done does the step", the holder and agent requirements, and "troupe done can be rehearsed"; `troupe done
  --help` names every flag.
- [x] 5.4 The brief and lineage (D15): the next step's brief from the person's run; `landing_approvals` reads the
  person's entry; the run summary has no audit. Verify: the `flows` brief and "builds on the person's commit" scenarios,
  the `lineage` scenarios through the event store, and the `effects` scenario.

- [x] 5.5 The visit limit (D19, owner Q15: C): `troupe done` whose exit routes to a step past its visit limit refused
  with `step.visit-limit` (its code, schema branch and reference row), naming the limit and the exits still open;
  with `--override`, `end_person` records `failed`, reason `visit-limit`, as the person's with role and holder, and the
  `failed` route is taken; the rehearsal's `doing.visitLimit` and its line; troupe's `timeout` exit to a step past its
  limit fails as troupe's. Verify: `test_person_step_loops_integration.py` (the refusal, done and rehearsed; the
  override; its rehearsal against the schema; the timeout), the CLI's refusal, rehearsal, override and logs in
  `test_cli_person_step_loop_integration.py`, `test_cli_done_lines_unit.py`, and `test_client_done_schemas.py`.

## 6. The deadline

- [x] 6.1 Resume at a person step (D4): before the deadline refused, after it `Run.Exited timeout` by troupe with role
  and `holder: true` and the route; no `timeout` refused; a late done recorded; perform's `--timeout` ignored. Verify:
  integration tests with a fixed clock for every scenario under "A person step's timeout is its deadline".
- [x] 6.2 Other commands at a person step (review of bc8b6adf): accept, answer, diff of the person's run and discard
  of one of its runs say it waits for a person who holds the role, name `troupe done`, and name `troupe resume` only
  with a deadline; `performance.waiting`'s `until` is the deadline. Verify: integration tests for every scenario under
  "Other commands at a person step name troupe done".

## 7. Clean-up

- [x] 7.1 With the settle paths (D5): the landing, a `discard` end, `troupe discard` and later work settling remove a
  person step's worktree and delete its branch, or keep it with `step.branch-kept`. Verify: integration tests for every
  scenario under "A person step's branch is cleaned up when its changes settle" and the `run-workspaces` deletion
  scenarios, checking `git branch --list` afterwards; `troupe discard` reports each branch it deleted or kept
  (`branches`, `deleted branch …`) and names only what's still there (D5), checked by the CLI and unit tests of its
  lines and the result's schema.
- [x] 7.2 Rehearsing a discard (D5, coordinator decision 2026-12-26: A): `--rehearse` says `would delete branch …` or
  `would keep branch …: <reason>`, decided by the discard's own selection and the port's `branch_kept`, deleting
  nothing. Verify: integration tests that rehearse and then discard the same state, for a branch deleted, moved on,
  checked out elsewhere and reached by the sweep, asserting the two results' branches match; the git backend's
  `branch_kept` test; unit tests of the prediction and the CLI's lines.

## 8. Status and logs

- [x] 8.1 Status (D7, D16): the three lines, marked and ordered with questions and cues; the deadline and overdue hint;
  `troupe status <performance>`'s direction and briefs; logs' start and done lines and the no-audit line; every message
  read against the owner's wording request. Verify: CLI integration tests for every `status-and-logs` scenario of this
  change, as sam, as ada, as bob and with no people configured.

## 9. Docs

- [x] 9.1 A stagecraft page, "Do a step yourself": a flow with a person's `review`, where to work, committing, `troupe
  done` with each exit, rehearsing it, the deadline, what happens to the branch, whose commit the work so far is (the
  person's identity, signing and hooks; hooks an agent changed run as changed, with no pause; no terminal, so no
  passphrase prompt). The CLI reference's `done`; flows, roles-and-actors, configure-roles, events and lineage; the glossary's *step* (a person's
  step). Verify: the docs build and link checks pass, and each command on the new page is run by a docs test or matches
  a CLI test's output.

## 10. Integration

- [x] 10.1 The whole flow: `write` (scripted agent) → `review` (person) amend → `write` → `review` approve → land,
  through the CLI against git, with lineage, logs and the branch cleaned up. Verify: one end-to-end test
  (`test_cli_person_step_loop_integration.py`), the loop's core tests (`test_person_step_loops_integration.py`: the
  amend brief, each visit's branch kept until the landing, and an overdue step's `timeout` exit looping back), and `uv
  run scripts/check.py` passes.

## Workflow follow-up

- Linux and Windows CI passes `test_git_branches.py` (task 1.2) on the PR, once it's marked ready.
- Archive (`/openspec-archive-change`) amended into the last implementation commit once the review is clean.
- After the merge: comment on #901 with the PR and the archived change; check #901 closed and its card is Done.
