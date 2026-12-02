"""The plugins installed with troupe, looked up once per process (spec: installation, "The
installed plugins are looked up once per process"; entry-points-once design D1, D2).

Every loader (stages, VCS adapters, artifact stores, event stores, identity sources) asks here
with its entry-point group, instead of scanning every installed distribution itself. What's
installed can't change while a process runs, so the first scan serves the rest. Only the lookup is
kept: loading an entry point still happens at each ask, so a plugin that fails to load fails each
time."""

import importlib.metadata

_scanned: importlib.metadata.EntryPoints | None = None


def entry_points(*, group: str) -> dict[str, importlib.metadata.EntryPoint]:
    """The entry points installed in ``group``, by name: a new dict each time, from this process's
    one scan. A name registered twice keeps the last, as importlib.metadata lists them."""
    global _scanned
    scanned = _scanned
    if scanned is None:
        # The one group-less scan check_paths_reach.py allows (design D3): it loads nothing, and
        # each loader names its group at its own call to this function.
        scanned = importlib.metadata.entry_points()
        _scanned = scanned
    return {entry.name: entry for entry in scanned.select(group=group)}


def forget() -> None:
    """Drop the kept scan, so the next ask scans again: for a test that installs or fakes a plugin
    in this process."""
    global _scanned
    _scanned = None
