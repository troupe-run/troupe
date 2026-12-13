# Proposal

## Why

A probe, never to merge (owner decision, 2026-12-13): fix-queue-flakes needs troupe#777, #779 and #780 reproduced on Windows,
where only a ready pull request runs CI's legs. This pull request repeats both tests' old bodies with diagnostics
(before) and the fixed tests (after), measures how soon Windows reuses an ended process's id, and samples the boot
time behind the namespace token. It also repeats #780's test (two answers at once), failing with the refusing lock's
path and the stack that took it. A second round records, at the claim's own check, which branch makes it say running. It is closed unmerged once the Windows legs are read.

## What Changes

- `packages/troupe/tests/integration/test_probe_queue_flakes.py`, Windows only.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None.

## Impact

Tests only, on this branch only.
