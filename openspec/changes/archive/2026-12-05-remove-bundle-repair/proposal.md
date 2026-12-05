# Proposal

## Why

#638 (PR #639) added a one-off repair so the bundle could be released again at 0.5.0: `"release-as": "0.5.0"` on
`troupe-run`'s entry and a top-level `"bootstrap-sha"` at `troupe-run-v0.4.0`'s commit, in both release configs.
`troupe-run-v0.5.0` is now released again (#637 merged, install check green), so the repair has done its job. It
must go before the bundle's next release: `release-as` would hold the bundle at 0.5.0, whose tag already exists, and
release-please would skip the release without saying so (#642).

## What Changes

- Remove `"release-as": "0.5.0"` from `troupe-run`'s entry in `release-please-config.json` and
  `release-please-config.bundle-deferred.json`.
- Remove the top-level `"bootstrap-sha"` from both configs. With `troupe-run-v0.5.0` released, release-please finds
  every component's last release again and has no reason to bootstrap.
- `contributing/releasing.md`'s "Forcing a version" section describes the repair as done, not as holding.
- The release-notes test's exemption for a version being released again (`rereleasing` in
  `scripts/tests/unit/test_release_notes.py`) lapses by itself: no entry sets `release-as` any more. Its docstring
  says so; the code and its fixture tests are unchanged.
- Commit type `chore`: no file under a release-please package path changes, so it releases nothing.

## Capabilities

None changed: the releases spec never named the repair, and release behaviour returns to what it already says.

## Impact

`release-please-config.json`, `release-please-config.bundle-deferred.json`, `contributing/releasing.md`, and a
docstring in `scripts/tests/unit/test_release_notes.py`.
