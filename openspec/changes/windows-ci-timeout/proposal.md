# Proposal

## Why

#684: the Windows `check` legs are cancelled at their 30-minute job limit on slow runners while every test passes,
so pull requests can't merge. troupe#666's Windows 3.14 leg was cancelled at the limit four times out of four with
all 9,833 tests passing. Across the last 45 full Windows legs, on one runner image, pytest's wall clock ranged from
978 s to 1,740 s or more (about ×1.7): the runner's speed sets the time, not the change. On the slowest runners seen,
the whole job takes about 31–33 minutes. The owner decided on 2026-12-06 to raise the Windows legs to 45 minutes,
replacing the 2026-12-03 decision to keep 30 and re-run. The speed-up is the follow-up, troupe#683.

## What Changes

- **The Windows `check` legs' `timeout-minutes` is 45** (design D1). Linux and macOS legs stay at 30: a matrix
  expression picks the limit by `matrix.os`, so a hang there still fails at 30.
- **ci.yml's comment above `timeout-minutes` cites both owner decisions** (2026-12-03: keep 30, re-run; 2026-12-06:
  Windows to 45, replacing it), with the evidence in one line and a pointer to #684 and troupe#683.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none). No spec states the job limit; this is CI configuration, so the change sets `skip_specs: true`.

## Impact

- `.github/workflows/ci.yml`, job `check-legs`: `timeout-minutes` and its comment.
- A real hang on Windows now takes 45 minutes to fail instead of 30.
- `contributing/testing.md` refers to the leg's own timeout without a number, so it needs no change.
