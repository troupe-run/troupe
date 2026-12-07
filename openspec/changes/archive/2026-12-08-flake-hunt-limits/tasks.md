# Tasks

## 1. State the limits

- [x] 1.1 Add "On a shared machine" to `contributing/flake-hunt.md` after the introduction (design D1): the four
  limits, the 2026-11-12 reason, and links to CLAUDE.md "Several worktrees at once" and infrastructure's
  `docs/pull-requests.md#working-on-a-pull-request` (design D2).
- [x] 1.2 In the campaign section, say how its default `--loads 0,2` and its one-hunt-at-a-time order fit the limits,
  and that the campaign runs under the slot (design D3). Confirm `LOADS = (0, 2)` in `scripts/flake_campaign.py`.

- [x] 1.3 `contributing/working-on-a-pr.md`, "The local machine", restated the limits (as "N of 2 to 4" and "load under
  about 40"): replace them with a link to the new section, so they're stated once (design D4).

## 2. Verify

- [x] 2.1 Both links resolve: the CLAUDE.md heading exists, and infrastructure's `docs/pull-requests.md` on main has
  "## Working on a pull request" with the full-check slot in it.
- [x] 2.2 The limits appear once in `contributing/flake-hunt.md` (no other place restates them).
- [x] 2.3 `uv run scripts/check.py` passes (with the full-check slot): the commit's guard hook ran it at the scope
  this change touches (`--scope docs`), all gates passed in 92s.

## Workflow follow-up

- Archive the change on the branch once CI passes.
- After the merge: check #710 closed and its card says Done, and comment on it with the PR and the archived change.
  troupe-run/infrastructure#517 closes with troupe-run/infrastructure#534, not here (#710's done-when, updated
  2026-12-08).
