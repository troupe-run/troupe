# Proposal

## Why

The coordination contract in troupe-run/claude-plugins (`plugins/troupe-coordination/contract/`, from
[claude-plugins#1](https://github.com/troupe-run/claude-plugins/pull/1)) now fixes the events a worker sends to the
orchestrator, and the orchestrator's replies. `CLAUDE.md`'s "Several worktrees at once" section still shows the old
ones (`#<n> needs: ...`, "ready to merge", "wait for its go"), so every worker in troupe meets a difference between
this repository's docs and the contract it's told to follow (troupe-run/troupe#688, which arose from
troupe-run/infrastructure#489).

## What Changes

- `CLAUDE.md`, "Several worktrees at once": point at the contract as the one place the events are defined, instead of
  restating them, and name the events this repository's process relies on with the contract's spelling:
  - `#<n> blocked: ...` (with the exact command and a link) replaces `#<n> needs: ...` for what only the owner can do.
  - `#<n> ready to queue: ...` replaces "ready to merge".
  - The full-check slot: `#<n> slot: request`, wait for `#<n> slot: go`, `#<n> slot: done` when the commit lands; on
    `#<n> slot: withdrawn`, stop or don't start, and reply `slot: done`.
- The slot's process rules (one full check across every worktree, a guard commit included, kept until the commit
  lands, never started on a quiet-looking machine without the go) stay in `CLAUDE.md`: the contract leaves process
  rules to each repository's `CLAUDE.md`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. This is a contributor-docs change; no spec-level behaviour of troupe changes, so the change sets `skip_specs`.

## Impact

`CLAUDE.md` only. No code, tests or specs. `contributing/quality-gates.md` refers to the section by name, which is
unchanged.
