# Design

## Context

The source is the 2026-12-05 memory review (`memory-review-troupe.md` sections 4a-4h and 5, and Targets 1 and 2 of
`memory-review-orchestrator.md`, kept outside the repository). Section 4i is for other repositories and is left out.
The review's wording was written against `origin/main` at 237a90c1; each claim was checked again before writing.

## Decisions

### D1. Where each item goes

CLAUDE.md stays lean: rules every session needs on every change. Traps and recipes go to two new contributor docs
with one pointer from CLAUDE.md, so a reader finds them without loading them every time. Design constraints go in
`openspec/config.yaml`, which every proposal reads. Release and gate lessons go in the doc that already covers that
subject.

### D2. Corrected while checking

- The check legs' timeout is **30 minutes** (`.github/workflows/ci.yml`, owner 2026-12-03), not 45: the issue and
  `pyproject.toml`'s comment above `faulthandler_timeout` predate 144233bb. The docs name `ci.yml` as the source. The
  stale code comment is left for a code change.
- `.gitattributes` holds only `* text=auto eol=lf`, so the review's "troupe's config and event files are `-text`" is
  dropped; the byte-exact advice stands on its own (`write_text` writes CRLF on Windows).
- The scheduled mutation run on `main` is nightly (`cron: "23 3 * * *"` in infrastructure's `mutation.yml`), while
  quality-gates.md's "Weekly" section says Sunday. That section belongs to #455, so new text says "the next scheduled
  run" and doesn't contradict either.
- The release PR's body copying `Closes #n` was confirmed on troupe#637 (it closes #593).
- "Hold other merges until the bundle has released" predates the bundle gate (#638), which defers the bundle's
  commits rather than losing them. The part still true is the cost: every push to `main` rebuilds the open release
  pull request and restarts its checks. With auto-merge on, holding means the `hold` label, which anyone may add.

### D3. Left out

- The `.pth` recipe for patching code on a branch with no change: it reads as a route round `edit-branch-change`,
  which needs the owner's word before it's documented (guard rule: an undocumented route is a gap, not permission).
- Owner-personal or session-only memories, and the orchestrator's own setup (names, channel): the CLAUDE.md section
  describes the orchestrator generically.
- The flake-hunt trap "hunt one scope at a time": `guard_pytest` now tags each test by its own directory, and the
  campaign's default selection (#100) mixes scopes, so the teardown errors it described no longer follow from mixing.
- The OpenSpec traps are kept as far as the CLI pinned by `guard.yml` (2.0.0) confirms them in a scratch probe: the
  500-character rule, a MODIFIED requirement growing past it caught only after archiving, a MODIFIED block that omits
  or renames a scenario refused, REMOVED and ADDED sharing a name refused, and a delta's Purpose ignored with a
  warning at archive.

### D4. Local mutation runs

Owner decision (2026-12-05): local runs are allowed with limits: unit tests only, one module at a time, holding the
full-check slot; signal or process code runs in a container; never the full suite. It goes in quality-gates.md's
mutation section, with the macOS `mutant_memory_mb` trap that makes a local score meaningless unless it's nulled in a
throwaway clone. infrastructure's development-workflow.md says "Mutation runs happen only in CI";
troupe-run/infrastructure#480, which carries the same decision, brings it in line.

## Risks

- Docs drift again. Each section of the new docs names the issue or PR behind it, so a reader can check it.
