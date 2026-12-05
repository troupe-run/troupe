# Tasks

## 1. Remove the repair

- [x] 1.1 Remove `"release-as": "0.5.0"` from `troupe-run`'s entry and the top-level `"bootstrap-sha"` from
      `release-please-config.json` and `release-please-config.bundle-deferred.json`; `git grep -n
      'release-as\|bootstrap-sha' -- '*.json'` finds nothing, and `scripts/release_config.py`'s check (both configs
      differ only by the bundle's exclusion) passes.
- [x] 1.2 `contributing/releasing.md`'s "Forcing a version" describes the 0.5.0 repair as finished, and
      `rereleasing`'s docstring in `scripts/tests/unit/test_release_notes.py` says no entry sets `release-as` now.
- [x] 1.3 The exemption lapses by itself: `rereleasing(REPO)` is `[]`, and
      `uv run pytest scripts/tests/unit/test_release_notes.py scripts/tests/workspace/unit/test_release_config.py`
      passes.
- [x] 1.4 No changed file is under a release-please package path (checked against `release-please-config.json`'s
      `packages`), so the commit is `chore`; `uv run scripts/check.py` passes.

## Workflow follow-up

- Archive on the branch before merging; after the merge, check the release-tags and release-notes jobs are green on
  main and comment on #642.
