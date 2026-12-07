# Design

## Context

See proposal.md. The limits come from the 2026-11-12 incident and are already stated in the orchestrator's `worker`
skill; infrastructure#534 (design D2) decided they belong in troupe's own doc for its tool, with the workflow docs
linking here.

## Goals / Non-Goals

**Goals:**

- The four limits and the reason, stated once, where someone running the hunt reads first.
- A link to where the full-check slot is described, rather than describing it again.
- The campaign section consistent with the limits.

**Non-Goals:**

- Enforcing the limits in `flake_hunt.py` (a cap on `--load`, a lock between hunts). Not asked for by #710; a
  candidate follow-up if the doc proves not enough.
- Describing the slot itself: CLAUDE.md and infrastructure's `docs/pull-requests.md` own that.

## Decisions

### D1: One section near the top, "On a shared machine"

After the introduction and before the campaign, so it's read before either command. The campaign and the examples
further down don't repeat the limits; the campaign section says only how its defaults fit them.

- **Alternative: a note beside each `--load 2` example.** Repeats the rule in five places, which is what #710 asks
  not to do.

### D2: Link to both slot descriptions

The slot is described in this repository's CLAUDE.md ("Several worktrees at once": how to ask for it) and in
infrastructure's `docs/pull-requests.md#working-on-a-pull-request` (what it is and when it's granted). #710 names the
latter for the slot itself; the former is the one a troupe contributor already has open. Link both, the infrastructure
one as the description.

### D3: The campaign default stays `--loads 0,2`

`LOADS = (0, 2)` in `scripts/flake_campaign.py`, and the campaign runs its hunts one after another, so it keeps every
limit as it is. The section adds that the whole campaign runs under the slot, and that `--loads` above 4 isn't
allowed on a shared machine.

### D4: The other restatement becomes a link

`contributing/working-on-a-pr.md` ("The local machine", "Load") stated the limits too, differently: "N of 2 to 4"
and "only when the 1-minute load is under about 40". The first reads as "4 is fine", not "2, never more than 4"; the
second is the slot's grant condition, which the slot already covers. It now links to the new section and keeps its
own advice (ask before saturating the CPU; verify a timing fix by mutation and CI, not local stress).

## Risks / Trade-offs

- A campaign takes 1.75 to 3.5 hours, and holding the slot that long blocks other worktrees' full checks and commits.
  That's the rule as #710 states it; this change doesn't decide how the slot is shared over a long campaign.
