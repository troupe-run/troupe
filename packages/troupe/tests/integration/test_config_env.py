"""An actor's and the theatre's env: the variables their runs pass through, by name (spec: actors,
config-files; env-passthrough design D1)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configtesting import TESTER
from gitrepo import Repo
from protocol_schemas import check_error
from runtesting import ADA, theatre
from storetesting import git_service
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.errors import TroupeError

TESTER_PATH = ["actors", "tester"]


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return theatre(tmp_path)


def _set(repo: Repo, path: list[str], value: Any) -> Any:  # noqa: ANN401
    session = Session(theatre=repo.path, env=dict(ADA))
    params = {"operations": [{"path": path, "value": value}]}
    return asyncio.run(call("config-set", params, session, lambda _: None))


def _events(repo: Repo) -> list[Any]:
    return git_service(repo).history(aggregate.STREAM)


def test_an_actor_s_env_is_recorded_and_written_to_its_file(repo: Repo) -> None:
    _set(repo, TESTER_PATH, TESTER)
    _set(repo, [*TESTER_PATH, "env"], ["VIRTUAL_ENV", "GITHUB_TOKEN"])
    text = (repo.path / ".troupe" / "actors" / "tester.yaml").read_text("utf-8")
    assert "env:\n  - VIRTUAL_ENV\n  - GITHUB_TOKEN\n" in text
    assert len(_events(repo)) == 2


def test_the_theatre_s_env_is_recorded_and_written_to_theatre_yaml(repo: Repo) -> None:
    _set(repo, ["theatre", "env"], ["GITHUB_TOKEN"])
    text = (repo.path / ".troupe" / "theatre.yaml").read_text("utf-8")
    assert "env:\n  - GITHUB_TOKEN\n" in text


@pytest.mark.parametrize(
    ("path", "value", "secret"),
    [
        pytest.param([*TESTER_PATH, "env"], ["GITHUB-TOKEN"], None, id="a dash"),
        pytest.param([*TESTER_PATH, "env"], ["9LIVES"], None, id="a leading digit"),
        pytest.param([*TESTER_PATH, "env"], [""], None, id="empty"),
        pytest.param(
            [*TESTER_PATH, "env"], ["GITHUB_TOKEN=abc123secret"], "abc123secret", id="a value"
        ),
        pytest.param([*TESTER_PATH, "env"], ["A", "A"], None, id="a name twice"),
        pytest.param([*TESTER_PATH, "env"], [f"N{i}" for i in range(65)], None, id="65 names"),
        pytest.param([*TESTER_PATH, "env"], ["X" * 129], None, id="a name too long"),
        pytest.param(["theatre", "env"], ["1PASSWORD"], None, id="the theatre's"),
        pytest.param([*TESTER_PATH, "env"], [{"name": "CI"}], None, id="an item with no mask"),
        pytest.param(
            [*TESTER_PATH, "env"], [{"name": "CI", "mask": "no"}], None, id="a mask not a flag"
        ),
        pytest.param(
            [*TESTER_PATH, "env"],
            [{"name": "CI", "mask": False, "value": "s3cret-value"}],
            "s3cret-value",
            id="an item holding a value",
        ),
        pytest.param(
            ["theatre", "env"], [{"name": "C-I", "mask": False}], None, id="a malformed name"
        ),
    ],
)
def test_a_malformed_env_is_refused_with_its_path_and_records_nothing(
    repo: Repo, path: list[str], value: list[str], secret: str | None
) -> None:
    _set(repo, TESTER_PATH, TESTER)
    with pytest.raises(TroupeError) as caught:
        _set(repo, path, value)
    assert caught.value.code == "config.invalid"
    check_error(caught.value.to_data())
    data = caught.value.to_data()
    assert data["details"]["path"][: len(path)] == path
    shown = str(data)
    if secret is not None:
        assert secret not in shown
    assert len(_events(repo)) == 1


def test_a_name_listed_with_mask_false_is_recorded_and_written(repo: Repo) -> None:
    _set(repo, TESTER_PATH, TESTER)
    _set(repo, [*TESTER_PATH, "env"], [{"name": "CI", "mask": False}, "GITHUB_TOKEN"])
    text = (repo.path / ".troupe" / "actors" / "tester.yaml").read_text("utf-8")
    assert "env:\n  - mask: false\n    name: CI\n  - GITHUB_TOKEN\n" in text


def test_an_empty_env_is_a_list_that_is_set(repo: Repo) -> None:
    _set(repo, TESTER_PATH, TESTER)
    _set(repo, [*TESTER_PATH, "env"], [])
    text = (repo.path / ".troupe" / "actors" / "tester.yaml").read_text("utf-8")
    assert "env: []\n" in text
