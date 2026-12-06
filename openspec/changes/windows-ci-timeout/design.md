# Design

## Context

`check-legs` in `.github/workflows/ci.yml` is one matrix job (Linux, macOS and Windows, each on Python 3.14 and 3.15,
plus the coverage leg) with a single `timeout-minutes: 30`. #684 lets the implementer raise only the Windows legs, or
all of them if splitting by OS isn't worth it. See proposal.md for the evidence.

## Goals / Non-Goals

**Goals:**

- Windows legs that pass on a slow runner finish instead of being cancelled.
- A hang on Linux or macOS still fails as soon as it did.

**Non-Goals:**

- Making the Windows legs faster (troupe#683).
- Changing any other job's limit.

## Decisions

### D1: Pick the limit per OS with a matrix expression

`timeout-minutes: ${{ matrix.os == 'windows-latest' && 45 || 30 }}`. GitHub evaluates expressions in a job's
`timeout-minutes`, with the `matrix` context available, so each leg gets its own limit from the one job definition.

- **Alternative: 45 for every leg.** One literal, but Linux and macOS legs finish well inside 30 (the evidence in
  #684 shows only Windows near the limit), so a hang there would cost 15 more minutes of a runner and of the author's
  wait for nothing. The expression is one line, so splitting is worth it.
- **Alternative: a `timeout` value in the matrix `include`.** `include` entries that match `os` add keys to existing
  legs, but that spreads the limit across the matrix and puts the comment away from `timeout-minutes`. The
  expression keeps the number and its reasons together.
- `&& 45 || 30` is safe as a ternary because 45 is truthy.

## Risks / Trade-offs

- [A real hang on Windows takes 45 minutes to fail, not 30] → Accepted by the owner's decision; the slowest passing
  job seen is about 33 minutes, so 45 still catches a hang with about 35% headroom over that.
- [A typo in the expression makes the job invalid, or evaluates to no limit] → The PR's own CI runs the legs: a
  workflow that doesn't parse fails at once, and each leg's limit is visible in the run. Verified in tasks.
- [Windows legs keep growing past 45] → troupe#683 is the follow-up that speeds them up.
