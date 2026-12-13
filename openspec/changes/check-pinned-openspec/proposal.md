# Proposal

## Why

The guard on GitHub validates every OpenSpec spec and active change strictly, with the OpenSpec version
`.github/workflows/guard.yml` pins (`OPENSPEC_VERSION`, 2.0.0). `scripts/check.py` doesn't run that validation at
all, and a contributor's own OpenSpec may be another version: 2.3.0 doesn't flag a requirement over 500 characters.
So a change passes every local check and then fails CI's guard. That cost a push, a CI round and a review round
twice in two days (troupe-run/troupe#755, #756). Issue troupe-run/troupe#759 asks for it to be fixed once, in the
check, not by each worker.

## What Changes

- `scripts/check.py` gains an `openspec strict` gate. It reads the pinned version from `guard.yml`, so the guard's
  pin stays the only one, and runs OpenSpec's strict validation of every main spec and active change with exactly
  that version, judging the result as the guard does (the guard's own reading and refusal, imported from the
  delivered `scripts/guard.py`).
- The version comes from an `openspec` on PATH when it reports the pin, otherwise from `npx` at the pin, offline
  first. When neither gives the pin (no Node, offline with nothing cached, a pin npm doesn't have, a version that
  reports something else), the gate fails naming the pin and the fix. It never skips quietly or falls back to
  another version. A `guard.yml` without exactly one well-formed pin fails the gate too.
- The gate runs on every local run, full or scoped, so a commit's check runs it. CI's legs don't run it, and say so
  in the log: the guard job already runs the same validation at the same pin, and a leg would only repeat it.
- The quality-check requirement that only the size gate reads OpenSpec artifacts changes: the new gate reads them
  too. The gate's own requirements go in a new spec, `openspec-gate`.

Out of scope: `guard.yml` and `scripts/guard.py` are delivered from troupe-run/infrastructure and don't change.
website and claude-plugins have the same gap; that's a follow-up for the coordinator, not this change.

## Capabilities

### New Capabilities

- `openspec-gate`: the check's `openspec strict` gate: strict validation at the guard's pinned version, its refusals,
  and leaving it to the guard job on CI. Its own spec, because `quality-check` is at the size gate's limit (owner,
  2026-12-13: split, never a size exception).

### Modified Capabilities

- `quality-check`: the size gate is no longer the only gate that reads `openspec/`; the OpenSpec gate does too.

## Impact

- `scripts/check.py`: one more gate.
- New `scripts/openspec_pinned.py`: reads the pin, finds that version, runs the validation through the guard's
  reading. Its unit tests in `scripts/tests/unit/`.
- Contributors need Node (`npx`) or the pinned OpenSpec on PATH to commit: the first run downloads the pin into
  npm's cache, later runs use the cache and work offline.
- `contributing/` docs name the new requirement.
