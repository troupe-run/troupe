# Proposal

## Why

troupe finds its installed plugins (stages, VCS adapters, artifact stores, event stores, identity sources) through
`importlib.metadata.entry_points()`, and it scans every installed distribution again at each of five sites, on every
command and every store it opens. #587's test-layer audit measured each scan at about 5 ms, or 12–15 ms under load:
53% of the one-line property test's time, and a cost users pay on every command
([#607](https://github.com/troupe-run/troupe/issues/607)). The installed plugins can't change while a process runs, so
the owner decided (2026-12-02) to look them up once per process. Git state is different: the owner ruled out caching
it (#604).

## What Changes

- **One lookup per process.** A new core module, `troupe.core.plugins`, scans the installed entry points once, the
  first time any site asks, and serves every group from that one scan. The five sites (`installed_stages`,
  `installed_adapters`, both `installed_stores`, `installed_sources`) ask it with their group, instead of calling
  `importlib.metadata.entry_points` themselves.
- **Behaviour is unchanged.** The same plugins are found, by the same names; an unknown name is refused with the same
  code and message (`stage.unknown`, `vcs.unknown-adapter`, `artifact.unknown-store`, `events.unknown-store`,
  `identity.unknown-source`); and a plugin whose module is broken fails when it's loaded, as now, since loading isn't
  cached.
- **Tests can reset it.** `troupe.core.plugins.forget()` drops the lookup, so a test that installs or fakes a plugin
  in-process sees it on the next ask.
- **The reach check still sees each group.** `scripts/check_paths_reach.py` reads each site's
  `entry_points(group=...)` call as now. The one group-less scan inside `troupe.core.plugins` is allowed there only,
  since it loads nothing; a group-less call anywhere else is still an error.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `installation`: adds that troupe looks up the plugins installed with it once per process.

## Impact

- `packages/troupe/src/troupe/core/plugins.py` (new), and the five sites in `stages.py`, `vcs.py`, `artifacts.py`,
  `identity.py` and `events/port.py`.
- `scripts/check_paths_reach.py` and its tests: the group-less scan in `troupe.core.plugins` is allowed.
- Tests: a core test that runs several commands in one process and counts one scan; unit tests of the module.
- No change to what any test suite reaches, so `scripts/check-paths.toml` is unchanged.
