# Proposal

## Why

Contributor knowledge has built up in agent session memories rather than in the repository (#674), so each session
sees a different, partly stale picture, and a person reading the repository sees none of it. A review on 2026-12-05
checked about 60 memories against `origin/main` and grouped what's still true by where it belongs. This change puts
that into the repository, so it's in one place and reviewed like everything else.

## What Changes

- **CLAUDE.md:** step 4 warns about closing keywords in prose; step 5 says how review fixes are committed (fold or
  stack) and how a worker pushes its own rewritten branch (the full-SHA lease); step 6 describes auto-merge, on since
  2026-11-28, instead of "the owner merges"; step 7 checks the issue closed and its card says Done; the commit line
  says `git commit -s`, never a hand-typed trailer, and subjects of 72 characters or fewer. A new section covers
  several worktrees at once (the orchestrator and the full-check slot) and points to the two new docs. "Follow its
  fix" names a route round the guard that has been tried (clearing `.hypothesis/`).
- **New `contributing/working-on-a-pr.md`:** traps and recipes for issues, proposing, OpenSpec, commits and the
  guard, Claude's review, waiting on GitHub, reading CI, checks that don't start, picking up a fix on `main`,
  rebasing, the merge queue, and the local machine.
- **New `contributing/testing.md`:** Windows CI, timeouts, hypothesis, test reach, and sizing a regression check.
- **`openspec/config.yaml`:** design constraints on loosening a safety rule, required fields pre-1.0, setting
  precedence, and documenting settings that steer where state is stored; the oob bullet gains the merge order.
- **`contributing/releasing.md`:** "Changing release tooling" and "After the release pull requests merge".
- **`contributing/quality-gates.md`:** archiving can push a spec past the size gate; a tests-only pull request's
  mutation comment says nothing; and the owner's decision (2026-12-05) on local mutation runs, with its limits.
- **`contributing/commands.md`:** a new error code lands with the code that raises it.
- **README.md:** the contributing row lists the two new docs.

Every claim was re-checked against `origin/main`; stale details are corrected (the check legs' timeout is 30 minutes,
`gh event listen` is allowed, the OpenSpec CLI is pinned at 2.0.0) and claims no longer true are left out (design.md
lists them). Documentation only: no code, test or spec changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None: no behaviour changes, so the change sets `skip_specs: true`.

## Impact

`CLAUDE.md`, `README.md`, `openspec/config.yaml`, and `contributing/` (two new files, three edited). The infrastructure
workflow doc still says mutation runs happen only in CI, which the owner's decision changes; troupe-run/infrastructure#480
brings it in line. The memory files themselves are left for the orchestrator.
