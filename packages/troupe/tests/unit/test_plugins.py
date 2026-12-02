"""The installed plugins are looked up once per process (spec: installation; entry-points-once
design D1, D2)."""

import importlib.metadata
import sys
from collections.abc import Iterator

import pytest

from troupe.core import artifacts, identity, plugins, stages, vcs
from troupe.core.errors import TroupeError
from troupe.core.events import port

GROUPS = ["troupe.stages", "troupe.vcs", "troupe.artifacts", "troupe.store", "troupe.identity"]
"""Written out, so check_paths_reach.py can read which groups these tests load."""
REAL = importlib.metadata.entry_points


@pytest.fixture
def scans(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, object]]]:
    """Each scan from here on, by its arguments; the lookup is forgotten before and after."""
    calls: list[dict[str, object]] = []

    def counted(**params: object) -> importlib.metadata.EntryPoints:
        calls.append(params)
        return REAL(**params)  # type: ignore[arg-type]

    plugins.forget()
    monkeypatch.setattr(importlib.metadata, "entry_points", counted)
    yield calls
    plugins.forget()


def _faked(monkeypatch: pytest.MonkeyPatch, *entries: importlib.metadata.EntryPoint) -> None:
    monkeypatch.setattr(
        importlib.metadata, "entry_points", lambda: importlib.metadata.EntryPoints(entries)
    )


# Requirement: The installed plugins are looked up once per process


def test_the_groups_here_are_the_five_loaders_groups() -> None:
    loaders = [stages, vcs, artifacts, port, identity]
    assert [loader.ENTRY_POINT_GROUP for loader in loaders] == GROUPS


def test_every_group_and_every_ask_is_served_by_one_scan(scans: list[dict[str, object]]) -> None:
    for _ in range(3):
        for group in GROUPS:
            plugins.entry_points(group=group)
        stages.installed_stages()
        vcs.installed_adapters()
        artifacts.installed_stores()
        port.installed_stores()
        identity.installed_sources()
    assert scans == [{}]


@pytest.mark.parametrize("group", GROUPS)
def test_each_group_finds_what_importlib_finds_for_it(
    group: str, scans: list[dict[str, object]]
) -> None:
    found = {name: entry.value for name, entry in plugins.entry_points(group=group).items()}
    assert found == {entry.name: entry.value for entry in REAL(group=group)}
    assert found


def test_each_ask_gets_its_own_dict(scans: list[dict[str, object]]) -> None:
    first = plugins.entry_points(group=stages.ENTRY_POINT_GROUP)
    first.clear()
    assert plugins.entry_points(group=stages.ENTRY_POINT_GROUP)


def test_forget_makes_the_next_ask_scan_again(scans: list[dict[str, object]]) -> None:
    plugins.entry_points(group=stages.ENTRY_POINT_GROUP)
    plugins.forget()
    plugins.entry_points(group=stages.ENTRY_POINT_GROUP)
    assert scans == [{}, {}]


def test_a_plugin_installed_after_the_lookup_is_found_once_it_is_forgotten(
    monkeypatch: pytest.MonkeyPatch, scans: list[dict[str, object]]
) -> None:
    assert "docker" not in stages.installed_stages()
    docker = importlib.metadata.EntryPoint(
        "docker", "troupe_docker:Docker", stages.ENTRY_POINT_GROUP
    )
    _faked(monkeypatch, docker)
    assert "docker" not in stages.installed_stages()
    plugins.forget()
    assert stages.installed_stages() == {"docker": docker}


def test_a_name_registered_twice_keeps_the_last(
    monkeypatch: pytest.MonkeyPatch, scans: list[dict[str, object]]
) -> None:
    group = stages.ENTRY_POINT_GROUP
    _faked(
        monkeypatch,
        importlib.metadata.EntryPoint("local", "first:Stage", group),
        importlib.metadata.EntryPoint("local", "second:Stage", group),
    )
    assert plugins.entry_points(group=group)["local"].value == "second:Stage"


def test_an_uninstalled_stage_is_refused_after_the_lookup_is_kept(
    scans: list[dict[str, object]],
) -> None:
    stages.installed_stages()
    with pytest.raises(TroupeError) as caught:
        stages.load_stage("docker")
    assert caught.value.code == "stage.unknown"
    assert caught.value.details["installed"] == sorted(stages.installed_stages())
    assert scans == [{}]


def test_a_plugin_that_fails_to_load_fails_each_time_it_is_asked_for(
    monkeypatch: pytest.MonkeyPatch, scans: list[dict[str, object]]
) -> None:
    module = "troupe_stage_that_cannot_load"
    monkeypatch.setitem(sys.modules, module, None)  # importing it raises ImportError
    _faked(
        monkeypatch,
        importlib.metadata.EntryPoint("broken", f"{module}:Stage", stages.ENTRY_POINT_GROUP),
    )
    for _ in range(2):
        with pytest.raises(ImportError, match=module):
            stages.load_stage("broken")
