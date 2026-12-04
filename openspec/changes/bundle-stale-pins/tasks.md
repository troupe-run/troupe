## 1. The behaviour that stays the same, first

- [x] 1.1 Add fixtures with the real files of two release pull requests: #552 (head d5bf691c, base its parent) and
  #637 as built after #635 (head 87775c3a, base 398c310a). Each holds `release-please-config.json`,
  `.release-please-manifest.json`, the bundle's `pyproject.toml` and its `CHANGELOG.md`, with the base's
  `CHANGELOG.md` beside them.
- [x] 1.2 Write the test for a pinning pull request releasing the bundle at its size: on #637's fixture, the config
  release-please runs with first doesn't exclude the bundle, the pinning commit is breaking, and the manifest gives
  `troupe-run` the next minor version. Run it on main's code before anything else changes, and record that it passed.

## 2. The gate

- [x] 2.1 `scripts/bundle_gate.py`: judge a tree against a base (design D2), with exit codes 0, 1 and 2, reading
  paths from the config and pins from the bundle's dependencies and extras. Tests: #552 is stale and names all 14
  components with both versions. #637 isn't stale. A tree whose changelog gains no section passes, whatever its pins.
  A bare member counts as lagging. A malformed file or an unknown base exits 2, naming it.
- [x] 2.2 Extend 1.2's test: the gate lets #637's shape through, so the deferred run doesn't happen.
- [x] 2.3 `scripts/check.py` runs the gate with its `--base`. Update the gate-list tests.

## 3. The deferred config

- [x] 3.1 Add `release-please-config.bundle-deferred.json`: the main config, with the bundle's exclusion.
- [x] 3.2 `scripts/release_config.py`: the deferred-config problem (design D3), with tests for a key changed in one
  config only, an entry changed, a missing file, and the main config excluding the bundle while a member is bare.
  Copy the file in `test_release_config.py`'s fixture.

## 4. The release workflow

- [x] 4.1 `release.yml`: in a `bundle-gate` job after release-please's, which `pin-bundle` doesn't depend on, find
  the open release pull request's head, check it out with its parent, run the gate, and run release-please again
  with the deferred config and `skip-github-release` when it's stale. Fail on exit 2.
- [x] 4.2 `test_release_workflow.py`: pin the steps' order, the deferred step's config file and inputs, its
  condition, the branch name, the checkout's depth and the base, and that `pin-bundle`
  keys off the `release-please` job alone.

## 5. The 0.5.0 repair (owner-approved exceptions)

- [x] 5.1 `"release-as": "0.5.0"` on `troupe-run`'s entry and top-level `"bootstrap-sha"` at c0ccaf9f, in both
  configs.
- [x] 5.2 Remove the stale 0.5.0 section from `packages/troupe-run/CHANGELOG.md`, in the repair's one `chore` commit
  with 5.1 and its docs. The configs and docs belong to no component, so the changelog is the only component path
  it touches.
- [x] 5.3 The real-changelog test in `test_release_notes.py` exempts only a version being released again (`release-as`
  equal to the manifest's version), with a test that any other missing section still fails (owner, 2026-12-04).

## 6. Docs and finish

- [x] 6.1 `contributing/releasing.md`: how the bundle is deferred, the deferred config, and the 0.5.0 repair as a
  one-off with its follow-up.
- [x] 6.2 Check every commit's paths against `release-please-config.json`'s package paths: only 5.2's touches one,
  and it's `chore`.
- [x] 6.3 `uv run scripts/check.py` passes.
