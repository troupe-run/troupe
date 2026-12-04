# Proposal: the bundle doesn't release at pins that lag its components

Issue: troupe-run/troupe#638. Its install check failed as #636.

## Why

Release pull request #552 (2026-12-04) released `troupe-run` at 0.5.0 in the same merge as 14 of its components,
before the pinning pull request (#635) had moved its pins. The Python 3.12/3.13 drop (ee03749, `feat!`) changed
`packages/troupe-run/pyproject.toml`, so release-please counted it towards the bundle. `troupe-run-v0.5.0` therefore
pinned every component at its previous release: a 0.5.0 bundle that installs troupe 0.4.0. The release install check
failed on all six legs (#636), and the documented install command moved to that tag.

Nothing stops it today. The bundle's commits are kept out of release pull requests only while it names a member bare
(refuse-bare-bundle-member). Once every member is pinned, any releasable commit that touches `packages/troupe-run/`
releases the bundle, whatever its pins say. The yearly Python bump touches every package, so this recurs each October.
The same happens when such a commit lands after a component release and before its pinning pull request merges.

## What Changes

- **The release workflow keeps the bundle out of a release pull request whose pins would lag.** After release-please
  builds the release pull request, a new `bundle-gate` job compares the bundle's pins on `main` with the manifest that
  pull request would merge. If the pull request releases `troupe-run` while any pin is below its component's version
  there, the job rebuilds the pull request with the bundle's commits excluded, so it releases the components and not the
  bundle. The commits aren't lost: once the pinning pull request merges, the next release pull request releases
  `troupe-run` counting them, at the size of the largest change it ships. The owner chose the mechanism (design D1):
  a second, committed release config that differs from `release-please-config.json` only in that exclusion, which
  the check keeps in step.
- **A pinning pull request still releases the bundle at its size.** When the pins match the manifest, nothing changes.
- **Repair of 0.5.0 (owner, 2026-12-04).** The owner deleted the `troupe-run-v0.5.0` release and tag. This change sets
  `"release-as": "0.5.0"` on `troupe-run`'s entry in `release-please-config.json`, so the open release pull request
  (#637) rebuilds as `troupe-run` 0.5.0 instead of 0.6.0, with the pins #635 moved. It also removes the stale 0.5.0
  section (the one pinning 0.4.0 components, from #552) from `packages/troupe-run/CHANGELOG.md`. Both are exceptions
  to `contributing/releasing.md`'s rules (nobody edits a changelog by hand; tags are never deleted), approved by the
  owner for this case alone. A temporary top-level `bootstrap-sha` at `troupe-run-v0.4.0`'s commit keeps
  release-please, which now finds no 0.5.0 release for the bundle, from reading its whole history, so the rebuilt
  section covers 0.4.0 → 0.5.0. Both keys come out in a follow-up after the release (design D5).
- **`contributing/releasing.md`** says how the bundle is held back, and records the 0.5.0 repair as a one-off.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `releases`: a new requirement, "The bundle doesn't release at pins that lag its components", with scenarios for the
  #552 shape (the same release pull request releases the components), a releasable bundle commit while a pinning pull
  request is pending, and a pinning pull request (unchanged: it releases the bundle at its size). The check that keeps
  the deferring config in step with the main one is part of it.

## Impact

- `.github/workflows/release.yml`: a new `bundle-gate` job runs the gate and a second release-please run; the
  `release-please` and `pin-bundle` jobs are unchanged.
- `scripts/`: a new gate script (decides from the pins and the release pull request's manifest), and
  `scripts/release_config.py` checks the second config.
- `release-please-config.json`: `release-as` on `troupe-run` (temporary), and a second config file beside it.
- `packages/troupe-run/CHANGELOG.md`: the stale 0.5.0 section removed. The file is under the bundle's directory, so the
  commit that does it must use a type that releases nothing (`chore`), as must every other commit here (design D6).
- Tests: the gate against #552's real manifests and pins, the pinning pull request's state after #635, the config
  check, and the workflow's shape.
- No Purpose changes, so troupe-run/infrastructure's `oob/troupe-spec-purposes.json` is untouched.
