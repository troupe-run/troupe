# Design

## Context

Source of truth: troupe-run/claude-plugins `plugins/troupe-coordination/contract/` (`README.md` and `events.json`) at
main `d971742a962bb556d2713bc4086e1ac2e7d6475f`, read 2026-12-07. Every event name and shape below is taken from
there, not from #688's summary.

- Event line: `#<n> <event>: <detail>` or `#<n> <event>`; `<repo>#<n>` when the issue is in another repository.
- Worker events (`events.json`, `from: worker`): `ack`, `status`, `slot: request`, `slot: done`, `question`,
  `blocked`, `ready to queue`, `finding`, `ready to remove`.
- Orchestrator replies (`events.json`, `replies`): `slot: go`, `slot: withdrawn`. A worker acts on `slot: go` only for
  its own issue while its request is open; on `slot: withdrawn` it stops or doesn't start, and replies `slot: done`;
  if it still needs the slot it sends a new `slot: request`.
- The contract says process rules, the full-check slot's conditions among them, are not part of it and live in each
  repository's `CLAUDE.md`.

## Decisions

- **Point, don't restate.** The section links the contract directory and names `events.json` as where events are
  spelled. It doesn't list every event: a list here would drift again the next time the contract changes. It names
  only the events troupe's own process steps lean on (`question`, `blocked`, `ready to queue`, and the slot exchange),
  each spelled exactly as in the contract.
- **Link `main`, not a pinned SHA.** The issue asks for the contract "on its main"; a pinned link would go stale
  silently. The SHA read for this change is recorded here.
- **Slot rules stay.** "One full check across every worktree, a guard commit included", "keep it until the commit
  lands" and "don't start on a quiet-looking machine without the go" are process rules, which the contract leaves to
  `CLAUDE.md`. Only the message names around them change.
- **"Wait for its go" becomes `#<n> slot: go`**, and the withdrawn exchange is added, since a worker that doesn't know
  `slot: withdrawn` would keep running after the orchestrator takes the slot back.

## Risks

- The contract may change again; the link to `main` keeps the pointer right, and the few named events are the only
  part that can drift.
