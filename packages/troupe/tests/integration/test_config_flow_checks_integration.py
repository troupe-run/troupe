"""A flow's per-step checks, end to end through the client protocol and git: an actor step's
performer, and references to the steps before it on the path from start, each refused naming the
step by its id, with nothing recorded (spec: flows, "A flow's steps must be performable";
step-references, "A reference must name something that will be there"; flow-steps-map design D11,
tasks 2.4)."""

import asyncio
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
from troupe.core.errors import TroupeError


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = make_repo(tmp_path, "theatre")
    (made.path / ".troupe").mkdir()
    return made


def _call(repo: Repo, method: str, params: dict[str, Any]) -> Any:  # noqa: ANN401
    session = Session(theatre=repo.path, env=dict(ADA))
    return asyncio.run(call(method, params, session, lambda _: None))


def _set(repo: Repo, path: list[str], value: object) -> Any:  # noqa: ANN401
    return _call(repo, "config-set", {"operations": [{"path": path, "value": value}]})


def _config(repo: Repo) -> dict[str, Any]:
    value = _call(repo, "config-get", {})["value"]
    return value if isinstance(value, dict) else {}


def _events(repo: Repo) -> list[Any]:
    return git_service(repo).history(aggregate.STREAM)


def _refused(repo: Repo, flow: dict[str, Any]) -> TroupeError:
    """Setting the flow ``release`` to ``flow`` is refused, and nothing is recorded or written."""
    before = len(_events(repo))
    with pytest.raises(TroupeError) as caught:
        _set(repo, ["flows", "release"], flow)
    assert caught.value.code == "config.invalid"
    assert len(_events(repo)) == before
    assert "release" not in _config(repo).get("flows", {})
    assert not (repo.path / ".troupe" / "flows" / "release.yaml").exists()
    return caught.value


def _wait(for_: object, sid: str) -> dict[str, Any]:
    return {"tool": "wait", "id": sid, "with": {"for": for_}}


# Requirement: A flow's steps must be performable


def test_a_step_whose_performer_works_in_the_theatre_is_refused_naming_the_step_and_workspace(
    repo: Repo,
) -> None:
    # spec: flows, "A step working in the theatre"
    _set(repo, ["actors", "writer"], {**TESTER, "workspace": "theatre"})
    error = _refused(repo, as_map([{"actor": "writer", "id": "write"}]))
    assert error.details["path"] == ["flows", "release", "steps", "write", "performer"]
    assert "step write's performer writer works in the theatre" in error.problem
    assert "actors.writer.workspace" in error.fix


def test_a_flow_naming_the_same_actor_in_two_steps_is_recorded(repo: Repo) -> None:
    # spec: flows, "The same actor twice"
    _set(repo, ["actors", "writer"], TESTER)
    flow = as_map([{"actor": "writer", "id": "draft"}, {"actor": "writer", "id": "redraft"}])
    before = len(_events(repo))
    _set(repo, ["flows", "release"], flow)
    assert len(_events(repo)) == before + 1
    steps = _config(repo)["flows"]["release"]["steps"]
    assert {sid: step["performer"] for sid, step in steps.items()} == {
        "draft": "writer",
        "redraft": "writer",
    }


# Requirement: A reference must name something that will be there


def test_a_reference_to_a_later_step_is_refused_naming_the_step_and_the_rule(repo: Repo) -> None:
    # spec: step-references, "A later step"
    _set(repo, ["actors", "writer"], TESTER)
    flow = as_map(
        [
            {"actor": "writer"},
            _wait({"step": "later", "output": "due"}, "pause"),
            _wait("1m", "later"),
        ]
    )
    error = _refused(repo, flow)
    assert error.details["path"] == ["flows", "release", "steps", "pause", "with", "for"]
    assert (
        "step pause (wait)'s with.for: later isn't before pause on the path from start, and a "
        "reference names a step before it"
    ) in error.problem
    assert "Name a step before pause." in error.fix


def test_an_output_the_actor_doesnt_declare_is_refused_naming_its_outputs(repo: Repo) -> None:
    # spec: step-references, "An actor step"
    _set(repo, ["actors", "writer"], {**TESTER, "outputs": {"pr": {"type": "number"}}})
    flow = as_map(
        [{"actor": "writer", "id": "write"}, _wait({"step": "write", "output": "url"}, "pause")]
    )
    error = _refused(repo, flow)
    assert error.details["path"] == ["flows", "release", "steps", "pause", "with", "for"]
    assert "step pause (wait)'s with.for: writer has no output url (its outputs: pr)" in (
        error.problem
    )
    assert "troupe config set actors.writer.outputs.url.type=<type>" in error.fix
