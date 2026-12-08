# Proposal

## Why

troupe-run/infrastructure#539 (troupe-run/infrastructure#537) changes the message the delivered
`scripts/runner_capacity.py` prints when a merge group's leg never gets a runner: it now says that auto-merge re-queues
the pull request, and gives the re-queue command only for when it didn't. Its `delivery preview (troupe)` check fails on
one troupe test that pins the old wording exactly (troupe-run/troupe#720). The development workflow ("The delivery
preview", "When it fails") says the target changes first, in its own pull request, and then the preview is re-run.

## What Changes

- `scripts/tests/unit/test_capacity_legs.py`: the merge-group lost-leg test accepts exactly two wordings, the one on
  troupe's `main` today and the one #539 delivers, and nothing else. Its name says it accepts either wording.
- `scripts/runner_capacity.py` doesn't change here: it is delivered from troupe-run/infrastructure
  (`.github/guard-delivery.json`), so its wording is #539's to change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The `quality-check` scenario "A leg never gets a runner in the merge queue" requires an error that names the leg
as runner capacity and gives the command to re-queue the pull request; both wordings meet it. The change sets
`skip_specs: true`.

## Impact

- One unit test in `scripts/tests/unit/`. No runtime code, no spec.
- After this merges, re-running the failed preview on troupe-run/infrastructure#539 should pass. Once #539 is applied
  to troupe, the old wording can be dropped from the test (a follow-up, not this change).
