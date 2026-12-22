"""Renames carried into flows whose steps are a map, end to end through the client protocol and
git: an actor's rename sets each step's performer, and a role's rename sets the actors' approvers
and each ask step's with.to, never a step's approvers (spec: config-renames, "An actor's rename
carries the flows that name it", "A role's rename carries the approvers that name it";
flow-steps-map design D10)."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from configtesting import TESTER
from flowmaps import as_map
from gitrepo import Repo, make_repo
from storetesting import ADA, git_service
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate

QA = "Checks behaviour before release"
SIGN_OFF: dict[str, Any] = {
    "tool": "ask",
    "id": "sign-off",
    "with": {
        "headline": "Ship it?",
        "synopsis": "The tests pass.",
        "answer": {"type": "yes-no"},
        "to": "qa",
    },
}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = make_repo(tmp_path, "theatre")
    (made.path / ".troupe").mkdir()
    return made


def _call(repo: Repo, method: str, params: dict[str, Any]) -> Any:  # noqa: ANN401
    session = Session(theatre=repo.path, env=dict(ADA))
    return asyncio.run(call(method, params, session, lambda _: None))


def _set(repo: Repo, *operations: tuple[list[str], object]) -> Any:  # noqa: ANN401
    ops = [{"path": path, "value": value} for path, value in operations]
    return _call(repo, "config-set", {"operations": ops})


def _mv(repo: Repo, old: list[str], new: list[str]) -> Any:  # noqa: ANN401
    return _call(repo, "config-set", {"operations": [{"path": new, "renamedFrom": old}]})


def _config(repo: Repo) -> dict[str, Any]:
    value = _call(repo, "config-get", {})["value"]
    return value if isinstance(value, dict) else {}


def _events(repo: Repo) -> list[Any]:
    return git_service(repo).history(aggregate.STREAM)


def _last_change(repo: Repo) -> list[dict[str, Any]]:
    """The entries of the last change recorded, as its event holds them."""
    entries = json.loads(_events(repo)[-1].state)["changes"]
    assert isinstance(entries, list)
    return entries


def _declare_qa(repo: Repo) -> None:
    _set(repo, (["roles", "qa", "description"], QA))


# Requirement: An actor's rename carries the flows that name it


def test_renaming_an_actor_two_steps_perform_sets_each_steps_performer_in_one_change(
    repo: Repo,
) -> None:
    # spec: config-renames, "A flow naming the actor twice"
    _set(repo, (["actors", "writer"], TESTER), (["actors", "reviewer"], TESTER))
    flow = as_map(
        [
            {"actor": "writer", "id": "draft"},
            {"actor": "reviewer", "id": "check"},
            {"actor": "writer", "id": "redraft"},
        ]
    )
    _set(repo, (["flows", "review"], flow))
    before = len(_events(repo))
    result = _mv(repo, ["actors", "writer"], ["actors", "author"])
    assert len(_events(repo)) == before + 1
    assert [entry["path"] for entry in result["entries"]] == [
        ["actors", "author"],
        ["flows", "review", "steps", "draft", "performer"],
        ["flows", "review", "steps", "redraft", "performer"],
    ]
    recorded = _last_change(repo)
    assert {tuple(e["path"]): e.get("after") for e in recorded if "renamedFrom" not in e} == {
        ("flows", "review", "steps", "draft", "performer"): "author",
        ("flows", "review", "steps", "redraft", "performer"): "author",
    }
    steps = _config(repo)["flows"]["review"]["steps"]
    assert {sid: step["performer"] for sid, step in steps.items()} == {
        "draft": "author",
        "check": "reviewer",
        "redraft": "author",
    }


# Requirement: A role's rename carries the approvers that name it


def test_renaming_a_role_sets_the_performers_approvers_and_nothing_on_the_flow(
    repo: Repo,
) -> None:
    # spec: config-renames, "A flow step's approvers"
    _declare_qa(repo)
    _set(
        repo,
        (["actors", "writer"], TESTER),
        (["actors", "reviewer"], {**TESTER, "approvers": ["qa"]}),
    )
    _set(repo, (["flows", "review"], as_map([{"actor": "writer"}, {"actor": "reviewer"}])))
    flow_before = _config(repo)["flows"]["review"]
    before = len(_events(repo))
    result = _mv(repo, ["roles", "qa"], ["roles", "quality"])
    assert len(_events(repo)) == before + 1
    assert [entry["path"] for entry in result["entries"]] == [
        ["actors", "reviewer", "approvers"],
        ["roles", "quality"],
    ]
    [approvers] = [e for e in _last_change(repo) if e["path"][0] == "actors"]
    assert approvers["after"] == ["quality"]
    config = _config(repo)
    assert config["actors"]["reviewer"]["approvers"] == ["quality"]
    assert config["flows"]["review"] == flow_before
    assert all("approvers" not in step for step in config["flows"]["review"]["steps"].values())


def test_renaming_a_role_sets_nothing_on_an_actor_that_names_another_role(repo: Repo) -> None:
    # spec: config-renames, "An actor that names another role"
    _declare_qa(repo)
    _set(repo, (["actors", "writer"], {**TESTER, "approvers": ["troupe", "director"]}))
    writer_file = repo.path / ".troupe" / "actors" / "writer.yaml"
    file_before = writer_file.read_bytes()
    result = _mv(repo, ["roles", "qa"], ["roles", "quality"])
    assert [entry["path"] for entry in result["entries"]] == [["roles", "quality"]]
    assert not any(e["path"][:2] == ["actors", "writer"] for e in _last_change(repo))
    assert _config(repo)["actors"]["writer"]["approvers"] == ["troupe", "director"]
    assert writer_file.read_bytes() == file_before


def test_renaming_a_role_a_flow_asks_and_its_performer_waits_for_sets_both(repo: Repo) -> None:
    # spec: config-renames, "A flow that asks and approves the same role"
    _declare_qa(repo)
    _set(repo, (["actors", "shipper"], {**TESTER, "approvers": ["qa"]}))
    _set(repo, (["flows", "release"], as_map([SIGN_OFF, {"actor": "shipper", "id": "ship"}])))
    before = len(_events(repo))
    result = _mv(repo, ["roles", "qa"], ["roles", "quality"])
    assert len(_events(repo)) == before + 1
    assert [entry["path"] for entry in result["entries"]] == [
        ["actors", "shipper", "approvers"],
        ["flows", "release", "steps", "sign-off", "with", "to"],
        ["roles", "quality"],
    ]
    carried = {tuple(e["path"]): e.get("after") for e in _last_change(repo) if "after" in e}
    assert carried == {
        ("actors", "shipper", "approvers"): ["quality"],
        ("flows", "release", "steps", "sign-off", "with", "to"): "quality",
    }
    config = _config(repo)
    assert config["actors"]["shipper"]["approvers"] == ["quality"]
    steps = config["flows"]["release"]["steps"]
    assert steps["sign-off"]["with"]["to"] == "quality"
    assert "approvers" not in steps["ship"]
    flow_file = repo.path / ".troupe" / "flows" / "release.yaml"
    assert "to: quality" in flow_file.read_text(encoding="utf-8")
