# Tasks

## 1. CLAUDE.md

- [x] 1.1 Rewrite "Several worktrees at once" to link the contract (`plugins/troupe-coordination/contract/` on
  claude-plugins' main) and use its events: `question`, `blocked` (not `needs`), `ready to queue` (not "ready to
  merge"), `slot: request` / `slot: go` / `slot: done`, and `slot: withdrawn` answered by `slot: done`. Keep the slot's
  process rules. Verify: every event name in the section appears, spelled the same, in the contract's `events.json`
  at the time of the check, and `grep -n 'needs:\|ready to merge' CLAUDE.md` finds nothing.
  Done 2026-12-07 against claude-plugins main d971742a: the section names `question`, `blocked`, `ready to queue`,
  `slot: request`, `slot: go`, `slot: done` and `slot: withdrawn`, all in `events.json`; the grep found nothing.
- [x] 1.2 Check nothing else in the repository (outside `openspec/changes/archive/`) shows the old events. Verify:
  `grep -rn '#<n> needs\|ready to merge' --include=*.md .` finds nothing outside the archive and this change's own
  artifacts (which quote the old events). Done 2026-12-07: nothing else.

## 2. Check

- [x] 2.1 Full `uv run scripts/check.py`, in the slot from the orchestrator. Verify: it passes, output kept in a
  scratch file. Done 2026-12-07 in the orchestrator's slot: "check: all gates passed" (10881 passed, 20 skipped).
