# Proposal

## Why

A CI leg GitHub couldn't get a runner for is cancelled after 15 minutes or more, and troupe's `check` then fails as if
a test had. infrastructure#454 (owner decision 2026-12-02: fix capacity drops centrally) delivered
`scripts/runner_capacity.py` and `.github/workflows/rerun-capacity.yml` to troupe on 2026-12-03. The re-run only
counts a failed aggregate as following a lost leg when the aggregate carries the annotation the script's `legs`
command writes, because GitHub's jobs API doesn't expose `needs`. troupe's `check` doesn't run `legs` yet, so
troupe's runs, the main source of capacity drops, are never re-run (#612).

## What Changes

- `ci.yml`'s `check` job runs the delivered `runner_capacity.py legs` before `check_result.py`, only when the legs'
  result isn't `success` or `skipped`. Each leg that never got a runner is named as "no runner (GitHub capacity), not
  a test failure", with what happens next (an automatic re-run, the manual re-run command, or the re-queue command).
- `check` gets `actions: read` and `checks: read`, to read its run's jobs and their annotations.
- `check`'s own decision is unchanged: `legs` always exits 0, so it can't turn a red `check` green. The 30-minute leg
  limit (#587) stays as it is.
- The delivered files aren't changed here; their source is troupe-run/infrastructure.
- `scripts/tests/unit/test_ci_workflow.py` pins the step, and a new test runs the command `ci.yml` writes against
  GitHub's recorded payloads for troupe's own capacity drop (troupe#608's queue run), and shows the delivered re-run
  then re-runs it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-check`: `check` names a leg that never got a runner as runner capacity, not a test failure, before it
  decides.

## Impact

- `.github/workflows/ci.yml` (`check` job: a step and two read permissions).
- `scripts/tests/unit/test_ci_workflow.py`, a new `scripts/tests/unit/test_capacity_legs.py`, and fixtures under
  `scripts/tests/fixtures/runner-capacity/` copied from infrastructure's.
- No package code, no dependency. Issue: troupe-run/troupe#612.
