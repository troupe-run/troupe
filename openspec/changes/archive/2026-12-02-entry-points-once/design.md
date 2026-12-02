# Design

## Context

Five core functions each build a name-to-entry-point map with `importlib.metadata.entry_points(group=...)`:
`stages.installed_stages`, `vcs.installed_adapters`, `artifacts.installed_stores`, `identity.installed_sources` and
`events.port.installed_stores`. Each call walks every distribution on `sys.path` and parses its `entry_points.txt`;
the group only filters the result. A command opens several of them (the event store opens the VCS adapter, the command
resolves identity, a run loads a stage and the artifact store), and the CLI or a long-lived server runs many commands
in one process.

`scripts/check_paths_reach.py` (spec: quality-check, "A scope runs exactly the suites that reach it") finds every call
named `entry_points` and reads its `group=` argument, so a suite that imports a loader reaches every package registered
in that group. A call whose group it can't read is an error, unless the module names known groups in strings.

## Goals / Non-Goals

**Goals:** one scan per process serves all five sites; a reset for tests; unchanged results and refusals; unchanged
test reach.

**Non-Goals:** caching what a plugin's `load()` returns, or the plugin objects built from it (a store or adapter is
per theatre); caching anything that can change while a process runs, such as git state (#604); changing the runner
plugins' lookup, which doesn't use entry points.

## Decisions

### D1. One module holds the lookup: `troupe.core.plugins`

`plugins.entry_points(*, group: str) -> dict[str, EntryPoint]` returns the group's entry points by name, from one
`importlib.metadata.entry_points()` scan kept in a module-level variable the first time it's needed. Each site becomes
`return plugins.entry_points(group=ENTRY_POINT_GROUP)`, keeping its name, its docstring and its callers. The returned
dict is a fresh copy each time, so a caller can't change what the next one sees.

Alternatives: `functools.cache` on each of the five functions keeps five scans per process, not one; caching
`importlib.metadata.entry_points` itself (patching the stdlib) would change it for every library in the process.

A duplicate name in one group (two distributions registering the same name) keeps today's behaviour: the dict keeps the
last one `importlib.metadata` lists, as the comprehension does now.

### D2. `forget()` resets it

`plugins.forget()` drops the kept scan, so the next ask scans again. A test that installs a distribution into the
running interpreter, or fakes `importlib.metadata.entry_points`, calls it first (and after, through a fixture, so it
doesn't leave its fake behind for the next test). Today no test does this in-process (the registration tests read
`importlib.metadata` directly, and install tests run a subprocess), so no existing test needs it; the new tests do.

The lookup isn't locked: two threads asking at once may each scan, and both results are the same, so the last one kept
is correct. That's simpler than a lock and still one scan in the normal case.

### D3. The reach check allows the one group-less scan, in `troupe/core/plugins.py` only

The sites keep a call named `entry_points` with `group=` a module constant, so `check_paths_reach.py` reads each
group exactly as now. The scan inside `plugins.py` has no group: by today's rule it is an error, and naming the five
groups in that module would make every module that imports `plugins` (every core loader) reach every adapter, widening
suites that today reach only some.

So the analysis allows a group-less `entry_points()` call in `packages/troupe/src/troupe/core/plugins.py` alone, named
in one constant with the reason: it lists entry points and loads none, and each loader that uses it names its group at
its own call. A group-less call in any other module is still an error, so a new loader still can't go unseen. A test
shows both.

## Risks / Trade-offs

- A plugin installed into a running process after the first lookup isn't seen until `forget()`. The owner decided this
  can't happen in practice (#607); a long-lived run server is restarted to pick up a new install, as it already must be
  to import new code.
- The test that counts scans patches `importlib.metadata.entry_points` for one test and restores it, with `forget()`
  before and after, so no other test sees the count's wrapper.

## Migration Plan

None: no stored state changes.
