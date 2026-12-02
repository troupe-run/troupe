# Tasks

## 1. The scan count, first (fails on main)

- [x] 1.1 Add `packages/troupe/tests/integration/test_plugins_integration.py`: in one process, run several commands
  through `troupe.cli.main` in a theatre, each of which opens the event store, the VCS adapter and the identity chain,
  counting calls to `importlib.metadata.entry_points` (design D2's fixture restores it). Verify: on main's code it
  counts 11 scans for four `config` commands and fails; the commands themselves exit 0.

## 2. One lookup per process

- [x] 2.1 Add `packages/troupe/src/troupe/core/plugins.py` with `entry_points(*, group)` and `forget()` (design D1,
  D2), and unit tests in `packages/troupe/tests/unit/test_plugins.py`: one scan across groups and asks, a fresh dict
  each ask, `forget()` scans again, the same names and values as `importlib.metadata.entry_points(group=...)` for
  each of the five groups. Verify: `uv run pytest packages/troupe/tests/unit/test_plugins.py` passes.
- [x] 2.2 Point the five sites at it (`stages.py`, `vcs.py`, `artifacts.py`, `identity.py`, `events/port.py`).
  Verify: 1.1's test passes; the unknown-name tests (`test_stages.py`, `test_artifacts.py`, and the vcs, events and
  identity ones) pass unchanged.
- [x] 2.3 Add the installation delta's "fails to load" scenario as a test: a fake group-entry whose module raises,
  asked for twice in one process, fails both times. Verify: the test passes.

## 3. The reach check

- [x] 3.1 Allow the group-less scan in `packages/troupe/src/troupe/core/plugins.py` only, in
  `scripts/check_paths_reach.py` (design D3), with tests in `scripts/tests/unit/test_check_paths_reach.py`: the
  allowed module reaches no group by its own call; the same call in another module is still the error. Verify: those
  tests pass, and `uv run scripts/check_paths_reach.py` (or the reach test on the real repository) reports
  `scripts/check-paths.toml` unchanged and agreeing.
- [x] 3.2 Say how loaders find plugins, and how a test resets the lookup, in `contributing/event-store.md`'s
  Adapters section. Verify: the paragraph names `troupe.core.plugins.entry_points` and `plugins.forget()`.

## 4. Check

- [x] 4.1 Run the scoped suites touched (core unit and integration for these files, the scripts reach tests), then ask
  the orchestrator before the full `uv run scripts/check.py`. Verify: it passes.
- [x] 4.2 `openspec validate entry-points-once --strict` passes.
