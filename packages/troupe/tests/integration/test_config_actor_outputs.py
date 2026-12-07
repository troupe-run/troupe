"""An actor's declared outputs, checked when they're set and when a hand edit is swept (spec:
step-tools, "An actor may declare outputs"; agent-step-tools design D1): each output's name and
declaration are read with the plugin SDK's reader, and a refusal names the actor, the output and
the field, never the value."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configtesting import TESTER
from gitrepo import Repo, make_repo
from storetesting import ADA
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config.kinds import problems
from troupe.core.errors import TroupeError

PR = {"pr": {"type": "number", "description": "The pull request it opened."}}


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
    value = _call(repo, "config-get", {}).get("value")
    return value if isinstance(value, dict) else {}


def _refused(repo: Repo, outputs: object) -> TroupeError:
    with pytest.raises(TroupeError) as caught:
        _set(repo, ["actors", "writer"], {**TESTER, "outputs": outputs})
    assert caught.value.code == "config.invalid"
    assert "writer" not in _config(repo).get("actors", {})
    return caught.value


def test_an_actor_with_outputs_is_set_and_written_to_its_file(repo: Repo) -> None:
    optional = {"summary": {"type": "text", "required": False}}
    _set(repo, ["actors", "writer"], {**TESTER, "outputs": {**PR, **optional}})
    assert _config(repo)["actors"]["writer"]["outputs"] == {**PR, **optional}
    text = (repo.path / ".troupe" / "actors" / "writer.yaml").read_text(encoding="utf-8")
    assert "outputs:" in text
    assert "required: false" in text


def test_an_output_of_a_type_that_doesnt_exist_is_refused_naming_actor_output_and_field(
    repo: Repo,
) -> None:
    error = _refused(repo, {"pr": {"type": "integer"}})
    assert error.details["path"] == ["actors", "writer", "outputs", "pr"]
    assert "the output pr's pr.type" in error.problem
    assert "integer" not in error.problem


def test_a_bound_its_type_doesnt_take_is_refused_naming_the_field(repo: Repo) -> None:
    error = _refused(repo, {"pr": {"type": "number", "min": 2, "max": 1}})
    assert error.details["path"] == ["actors", "writer", "outputs", "pr"]
    assert "the output pr's" in error.problem


def test_an_output_name_that_isnt_a_name_is_refused_without_repeating_it(repo: Repo) -> None:
    error = _refused(repo, {"Bad Name": {"type": "number"}})
    assert error.details["path"] == ["actors", "writer", "outputs"]
    assert "an output's name isn't a name" in error.problem
    assert "Bad Name" not in error.problem


def test_required_that_isnt_yes_or_no_is_refused(repo: Repo) -> None:
    error = _refused(repo, {"pr": {"type": "number", "required": "yes"}})
    assert error.details["path"] == ["actors", "writer", "outputs", "pr"]


def test_setting_an_empty_group_of_outputs_leaves_none_as_any_empty_group_does(repo: Repo) -> None:
    _set(repo, ["actors", "writer"], {**TESTER, "outputs": {}})
    assert "outputs" not in _config(repo)["actors"]["writer"]


def test_an_empty_group_of_outputs_given_to_the_check_is_refused_saying_to_unset_it() -> None:
    [problem] = problems({"actors": {"writer": {**TESTER, "outputs": {}}}})
    assert problem.path == ("actors", "writer", "outputs")
    assert problem.rule == "it declares no outputs"


def test_outputs_that_arent_a_group_are_refused_by_the_schema(repo: Repo) -> None:
    error = _refused(repo, "pr")
    assert error.details["path"][:3] == ["actors", "writer", "outputs"]


def test_a_hand_edited_output_type_is_refused_by_the_sweep_as_setting_it_is(repo: Repo) -> None:
    _set(repo, ["actors", "writer"], {**TESTER, "outputs": PR})
    path = repo.path / ".troupe" / "actors" / "writer.yaml"
    text = path.read_text(encoding="utf-8")
    edited = text.replace("type: number", "type: integer")
    assert edited != text
    path.write_text(edited, encoding="utf-8")
    with pytest.raises(TroupeError) as caught:
        _config(repo)
    assert caught.value.code == "config.file-invalid"
    assert caught.value.details["file"] == ".troupe/actors/writer.yaml"
    assert "the output pr's pr.type" in caught.value.problem
    assert "Nothing was recorded" in caught.value.problem
