# Tasks

## 1. The flows matrix asks each question once per state (D1)

- [x] 1.1 Before changing it, make the matrix test fail on a planted wrong suggestion (a message naming a command the
  decider refuses), and record which messages its failure names. Verify: the failure lists the follow-up and the
  message on main.
- [x] 1.2 Group the follow-ups by command, ref and whether the first refusal said to wait. Judge, rehearse and
  re-judge each group once, and name every message in a failing group. Verify: the planted case from 1.1 fails again,
  naming every message that suggested it; all 48 cases pass; the git, `read_state` and fsync counts and the time of
  `test_flows_matrix.py`, before and after, are recorded in the PR.

## 2. Configured theatres from templates (D2)

- [ ] 2.1 Build the theatres that `flowtesting.actor`/`three_steps`/`flow` configure through `gitrepo.from_template`,
  keyed by the definitions, keeping a fresh build for tests whose claim is about defining config. Verify: the
  `test_flows_*.py` files and every user of the helpers pass; `TROUPE_TEST_THEATRE_COUNTS` shows copies replacing
  builds; the time per file, before and after, is in the PR.
- [ ] 2.2 Apply the same templates to the other heaviest builders the profile names (`test_run_gates.py`,
  `test_run_workspaces.py`, `test_run_changes.py`, `test_perform.py`), where their setup is configuration and not the
  claim. Verify: as 2.1.

## 3. The Windows legs' workers and Defender (D3)

- [ ] 3.1 Add the `PYTEST_XDIST_AUTO_NUM_WORKERS` scenario to `scripts/tests` for `check.py` (the count it names is the
  count of workers), and update check.py's docstring to cite the spec. Verify: the test passes, and fails if check.py
  stops passing `-n auto`.
- [ ] 3.2 In ci.yml, have the Windows legs print Defender's settings before the check, and set their worker count.
  Verify: CI runs at 4, 6 and 8 workers, recording each Windows leg's test time and any flake in the PR. Keep the
  fastest that adds no flake.

## 4. Measure against the targets

- [ ] 4.1 Run the full check locally at normal load (1-minute load under 20, the owner's worker count) and record its
  time. Verify: under 450 s, or the shortfall and the remaining measured levers are reported to the owner through
  the orchestrator before going on.
- [ ] 4.2 Record the Windows legs' times from the last two CI runs. Verify: each is comfortably under 30 minutes.

## 5. Lower the timeouts (D4)

- [ ] 5.1 Lower ci.yml's check-legs `timeout-minutes` to the slowest leg's tests time, plus the 5-minute stall limit,
  plus about 25%, rounded up to 5 minutes, with a comment citing #587. Update the stall-limit comment in
  `pyproject.toml`. Verify: `scripts/tests/unit/test_ci_workflow.py` passes, and the stall limit (300 s) is below the
  new timeout by more than the slowest leg's tests take.
- [ ] 5.2 Write the guard's new `CHECK_TIMEOUT_SECONDS`, sized the same way from 4.1's local time, into the PR body as
  an infrastructure follow-up, and raise it as an issue in troupe-run/infrastructure on the roadmap board. Verify: the
  issue exists and is on the board.

## 6. Follow-ups

- [x] 6.1 Raise a troupe issue for D5's two repeats inside one command, with their measured counts, saying to compute
  once and pass down, with no cache. Verify: the issue exists and is on the board. (troupe-run/troupe#604, filed by
  the orchestrator at the owner's word.)

## Workflow follow-up

- Archive the change on the branch before merging; after the merge, comment on #587 with the PR and the archived
  change.
