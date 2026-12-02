"""The installed plugins are looked up once per process (spec: installation; entry-points-once
design D1, D2).

Its tests that stay in their own process are in unit/test_plugins.py."""

import importlib.metadata
import io
from collections.abc import Iterator
from pathlib import Path

import pytest

from gitrepo import Repo
from runtesting import ADA, theatre
from troupe.cli import main
from troupe.core import plugins


def cli(*argv: str) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(list(argv), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    made = theatre(tmp_path)
    for name, value in {**made.env, **ADA}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    return made


@pytest.fixture
def scans(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, object]]]:
    """Each call to importlib.metadata.entry_points from here on, by its arguments; the lookup is
    forgotten before and after, so neither the count nor its wrapper reaches another test."""
    calls: list[dict[str, object]] = []
    real = importlib.metadata.entry_points

    def counted(**params: object) -> importlib.metadata.EntryPoints:
        calls.append(params)
        return real(**params)  # type: ignore[arg-type]

    plugins.forget()
    monkeypatch.setattr(importlib.metadata, "entry_points", counted)
    yield calls
    plugins.forget()


# Requirement: The installed plugins are looked up once per process


def test_several_commands_in_one_process_look_up_the_installed_plugins_once(
    repo: Repo, scans: list[dict[str, object]]
) -> None:
    commands = [
        (
            "config",
            "set",
            "actors.tester.runner=scripted",
            'actors.tester.effects.write=["out/**"]',
            'actors.tester.expect=["out/hello.txt"]',
            'actors.tester.options.script.steps=[{"exit": 0}]',
        ),
        ("config", "set", "actors.tester.character=Tests."),
        ("config", "get", "actors.tester.runner"),
        ("config", "unset", "actors.tester"),
    ]
    for command in commands:
        code, _, err = cli(*command)
        assert code == 0, (command, err)
    assert len(scans) == 1, scans
