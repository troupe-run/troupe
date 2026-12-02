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

Withdrawn by the owner's decision of 2026-12-02 ("Redirect #587 to a test-layer audit"): the test-layer audit's
moves replace it, in their own change, `test-layers`, under #587.

## 3. The Windows legs' workers and Defender (D3)

- [x] 3.1 Add the `PYTEST_XDIST_AUTO_NUM_WORKERS` scenario to `scripts/tests` for `check.py` (the count it names is the
  count of workers), and update check.py's docstring to cite the spec. Verify: the test passes, and fails if check.py
  stops passing `-n auto`.
- [x] 3.2 In ci.yml, have the Windows legs print Defender's settings before the check, and set their worker count.
  Verify: CI runs at 4, 6 and 8 workers, recording each Windows leg's test time and any flake in the PR. Keep the
  fastest that adds no flake. Result (PR #605, runs 46832789802 and 46847448169): Defender's real-time scanning is
  off and C:\ and D:\ are excluded, so it isn't a factor. Tests took 2,321 s at 6 workers (3.14), 2,184 s at 8 (3.15,
  with one #402 load flake, since fixed), 2,264 s at 8 (3.14) and 1,417 s at 4 (3.15). More workers than the 4 CPUs
  don't help, so the legs keep one per CPU, and the experiment and the Defender step are taken out again.

## 4. Measure against the targets, and 5. Lower the timeouts (D4)

Moved to the `test-layers` change, as its last commits (owner, 2026-12-02): the timeouts can only be sized from the
times after the test-layer moves, so that change's PR finishes #587. What moved: measuring the local full check against
450 s and the Windows legs against 30 minutes; lowering ci.yml's check-legs `timeout-minutes` and the stall-limit
comment in `pyproject.toml` per D4; and the guard's `CHECK_TIMEOUT_SECONDS` as an infrastructure issue.

## 6. Follow-ups

- [x] 6.1 Raise a troupe issue for D5's two repeats inside one command, with their measured counts, saying to compute
  once and pass down, with no cache. Verify: the issue exists and is on the board. (troupe-run/troupe#604, filed by
  the orchestrator at the owner's word.)

## Workflow follow-up

- Archive the change on the branch before merging; after the merge, comment on #587 with the PR and the archived
  change. #587 stays open: `test-layers` closes it.
