# Tasks

## 1. The step

- [x] 1.1 In `ci.yml`'s `check` job, add `permissions` (`contents: read`, `actions: read`, `checks: read`) and the
  "Which legs never got a runner" step (`id: capacity`) before "The legs' result", as design D1; verify with
  `uv run pytest scripts/tests/unit/test_ci_workflow.py`, and that `check`'s other steps are unchanged in the diff.

## 2. Tests

- [x] 2.1 Pin the step in `test_ci_workflow.py` (D4): order, condition, command pieces, `env`, permissions, and a
  broken copy of each named; verify the tests pass on the new `ci.yml` and fail on `main`'s.
- [x] 2.2 Copy infrastructure's troupe#608 fixtures (run, jobs, both annotations) into
  `scripts/tests/fixtures/runner-capacity/` with a README naming their source; add `test_capacity_legs.py` (D3)
  running the command `ci.yml` writes on them, for a pull request and a merge group, then the delivered `rerun`
  judgement with and without the line; verify it passes, and fails when the step's `HEAD_BRANCH` or `--event` is
  dropped.

## 3. Check

- [x] 3.1 Rebase onto main once troupe#616 merges, then `uv run scripts/check.py` passes (full check, with the
  orchestrator's slot).

## Workflow follow-up

- Draft PR closing #612; act on the review; mark ready; archive; owner merges.
- After the next troupe run with a never-started leg, link it on #612 as the live evidence.
