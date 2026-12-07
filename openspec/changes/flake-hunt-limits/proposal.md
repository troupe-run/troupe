# Proposal

## Why

troupe#710, arising from troupe-run/infrastructure#517 (pull request troupe-run/infrastructure#534):
`contributing/flake-hunt.md` shows `--load 2` in its examples but none of the limits on running a hunt on the shared
machine where several worktrees work at once. On 2026-11-12 one worker made load by hand, twenty busy loops, which
pushed the machine's load to 214, and every other session's guard hooks timed out. Infrastructure's
`docs/pull-requests.md` ("Agents working in parallel") now links to this page for the limits, and the `worker` skill
will point here rather than state them, so this page has to state them, once.

## What Changes

- **A section in `contributing/flake-hunt.md`, "On a shared machine"**, near the top, stating the four limits once:
  `--load` of 2, never more than 4; one hunt at a time across troupe's worktrees; only while holding the full-check
  slot; never load made by hand, the hunt's `--load` being the only way. It gives the 2026-11-12 incident as the
  reason, and links to the slot's description (CLAUDE.md, "Several worktrees at once", and infrastructure's
  `docs/pull-requests.md#working-on-a-pull-request`).
- **The campaign section says how it fits the limits**: its default `--loads 0,2` and its one-hunt-at-a-time order
  already do, so no code changes; a `--loads` value above 4 breaks them.

- **`contributing/working-on-a-pr.md`'s "Load" item links to the new section** instead of restating the limits in
  its own words ("N of 2 to 4", "load under about 40"), which didn't quite match them.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

(none). The limits are a rule for contributors on a shared machine, not behaviour of the hunt: `flake-hunt`'s spec
already requires the hunt's load and the per-platform instructions, and nothing the scripts do changes. So the change
sets `skip_specs: true`.

## Impact

- `contributing/flake-hunt.md` and `contributing/working-on-a-pr.md`. No code: `scripts/flake_campaign.py`'s `LOADS = (0, 2)` is within the limits.
- After the merge, troupe-run/infrastructure#517 can close once troupe-run/infrastructure#534 has merged too.
