"""Shared and reserved names end to end, through the client protocol and git: refused sets,
merges, renames, config recorded before the rules, and perform (spec: config, "Actors, roles and
flows share one set of names", "Some names are reserved"; config-renames, "Only a whole actor,
runtime, flow, role or person can be renamed"; shared-names design D2, D3)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configtesting import branched, merged_feature, on
from flowtesting import actor, flow
from gitrepo import Repo, make_repo
from perform_shared import nothing_written
from runtesting import INIT, OK, Harness, committed, script
from storetesting import ADA, git_service, snapshot
from troupe.core.client import messages as m
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate, names
from troupe.core.errors import TroupeError
from troupe.core.runs.perform import perform

ACTOR: dict[str, Any] = {"runner": "scripted", "options": script(INIT, OK), "expect": []}
QA = {"description": "Checks behaviour before release"}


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


def _mv(repo: Repo, old: list[str], new: list[str]) -> Any:  # noqa: ANN401
    return _call(repo, "config-set", {"operations": [{"path": new, "renamedFrom": old}]})


def _events(repo: Repo) -> list[Any]:
    return git_service(repo).history(aggregate.STREAM)


def _refused(repo: Repo, operation: dict[str, Any]) -> TroupeError:
    before = len(_events(repo))
    with pytest.raises(TroupeError) as caught:
        _call(repo, "config-set", {"operations": [operation]})
    assert len(_events(repo)) == before
    assert caught.value.code == "config.invalid"
    return caught.value


def _set_refused(repo: Repo, path: list[str], value: object) -> TroupeError:
    return _refused(repo, {"path": path, "value": value})


def _mv_refused(repo: Repo, old: list[str], new: list[str]) -> TroupeError:
    return _refused(repo, {"path": new, "renamedFrom": old})


def _before_the_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """Record config as troupe did before the shared and reserved names: undone by the caller."""
    monkeypatch.setattr(names, "shared_problems", lambda config: [])
    monkeypatch.setattr(names, "RESERVED_NAMES", {})


# Requirement: Some names are reserved


def test_declaring_the_role_troupe_is_refused_and_records_nothing(repo: Repo) -> None:
    error = _set_refused(repo, ["roles", "troupe", "description"], "Automatic checks")
    assert error.details["path"] == ["roles", "troupe"]
    assert "troupe itself, as its landing check is recorded" in error.problem


def test_troupe_from_inside_a_value_is_refused_naming_roles(repo: Repo) -> None:
    error = _set_refused(repo, ["roles"], {"troupe": QA})
    assert error.details["path"] == ["roles"]


def test_an_actor_named_discard_is_refused_naming_the_built_in_end(repo: Repo) -> None:
    error = _set_refused(repo, ["actors", "discard"], ACTOR)
    assert error.details["path"] == ["actors", "discard"]
    assert "a built-in end of a flow" in error.problem


def test_a_flow_named_stop_is_refused_naming_the_built_in_end(repo: Repo) -> None:
    _set(repo, ["actors", "writer"], {**ACTOR, "workspace": "worktree"})
    error = _set_refused(repo, ["flows", "stop"], {"steps": {"writer": {"performer": "writer"}}})
    assert error.details["path"] == ["flows", "stop"]
    assert "a built-in end of a flow" in error.problem


def test_an_actor_named_troupe_is_refused_naming_troupes_automatic_approver(repo: Repo) -> None:
    error = _set_refused(repo, ["actors", "troupe"], ACTOR)
    assert error.details["path"] == ["actors", "troupe"]
    assert "troupe itself, as its landing check is recorded" in error.problem


def test_config_already_holding_the_actor_troupe_refuses_any_change_naming_its_rename(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _before_the_rules(monkeypatch)
    _set(repo, ["actors", "troupe"], ACTOR)
    monkeypatch.undo()
    error = _set_refused(repo, ["roles", "qa", "description"], QA["description"])
    assert error.details["path"] == ["actors", "troupe"]
    assert "troupe config mv actors.troupe actors.<name>" in error.fix
    _mv(repo, ["actors", "troupe"], ["actors", "tester"])
    assert "troupe" not in _call(repo, "config-get", {})["value"]["actors"]


# Requirement: Actors, roles and flows share one set of names


def test_a_role_named_like_an_actor_is_refused_naming_both_and_the_rename(repo: Repo) -> None:
    _set(repo, ["actors", "qa"], ACTOR)
    error = _set_refused(repo, ["roles", "qa", "description"], "Checks behaviour")
    assert error.details["path"] == ["roles", "qa"]
    assert "an actor is named 'qa' too" in error.problem
    assert error.fix == "Rename one of them: troupe config mv roles.qa roles.<name>"


def test_an_actor_named_like_a_role_is_refused_naming_both(repo: Repo) -> None:
    _set(repo, ["roles", "qa", "description"], QA["description"])
    error = _set_refused(repo, ["actors", "qa"], ACTOR)
    assert error.details["path"] == ["roles", "qa"]
    assert "an actor is named 'qa' too" in error.problem


def test_a_flow_named_like_a_role_is_refused_naming_both(repo: Repo) -> None:
    _set(repo, ["actors", "writer"], {**ACTOR, "workspace": "worktree"})
    _set(repo, ["roles", "editor", "description"], "Edits the content")
    error = _set_refused(repo, ["flows", "editor"], {"steps": {"writer": {"performer": "writer"}}})
    assert error.details["path"] == ["flows", "editor"]
    assert "a role is named 'editor' too" in error.problem


def test_an_actor_named_director_is_refused_naming_the_built_in_role(repo: Repo) -> None:
    error = _set_refused(repo, ["actors", "director"], ACTOR)
    assert error.details["path"] == ["actors", "director"]
    assert "the built-in role is named 'director' too" in error.problem
    assert error.fix == "Rename the actor: troupe config mv actors.director actors.<name>"


def test_config_already_sharing_a_name_refuses_any_change_and_the_rename_fixes_it(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _before_the_rules(monkeypatch)
    _set(repo, ["actors", "qa"], ACTOR)
    _set(repo, ["roles", "qa", "description"], QA["description"])
    monkeypatch.undo()
    error = _set_refused(repo, ["roles", "ops", "description"], "Runs the deploys")
    assert error.details["path"] == ["roles", "qa"]
    assert "troupe config mv roles.qa roles.<name>" in error.fix
    _mv(repo, ["roles", "qa"], ["roles", "quality"])
    _set(repo, ["roles", "ops", "description"], "Runs the deploys")


# Requirement: Actors, roles and flows share one set of names (merges)


@pytest.fixture
def branches(tmp_path: Path) -> Repo:
    made = make_repo(tmp_path)
    branched(made, [(["roles", "ops", "description"], "Runs the deploys")])
    return made


def test_an_actor_and_a_role_taking_one_name_on_two_branches_conflict(branches: Repo) -> None:
    on(branches, "feature", [(["actors", "qa"], ACTOR)])
    on(branches, "main", [(["roles", "qa", "description"], QA["description"])])
    merged = merged_feature(branches)
    [conflict] = merged.conflicts
    assert conflict.rule is not None
    assert "share one set of names" in conflict.rule


# Requirement: Only a whole actor, runtime, flow, role or person can be renamed


def test_renaming_an_actor_to_a_roles_name_is_refused(repo: Repo) -> None:
    _set(repo, ["actors", "tester"], ACTOR)
    _set(repo, ["roles", "qa", "description"], QA["description"])
    error = _mv_refused(repo, ["actors", "tester"], ["actors", "qa"])
    assert "'qa'" in error.problem
    assert "share one set of names" in error.problem


def test_renaming_a_flow_to_a_reserved_name_is_refused(repo: Repo) -> None:
    _set(repo, ["actors", "writer"], {**ACTOR, "workspace": "worktree"})
    _set(repo, ["flows", "review"], {"steps": {"writer": {"performer": "writer"}}})
    error = _mv_refused(repo, ["flows", "review"], ["flows", "discard"])
    assert error.details["path"] == ["flows", "discard"]
    assert "discard is reserved" in error.problem


def test_renaming_an_actor_to_director_is_refused(repo: Repo) -> None:
    _set(repo, ["actors", "lead"], ACTOR)
    error = _mv_refused(repo, ["actors", "lead"], ["actors", "director"])
    assert "the built-in role is named 'director' too" in error.problem


# Requirement: Actors, roles and flows share one set of names (perform)


def _performed(made: Harness, name: str) -> TroupeError:
    before = snapshot(made.repo.path / ".troupe")
    parsed = m.PerformRequest.from_data({"actor": name})
    with pytest.raises(TroupeError) as caught:
        asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert nothing_written(made, before)
    assert caught.value.code == "config.invalid"
    return caught.value


def test_performing_a_name_an_actor_and_a_flow_hold_is_refused_naming_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = Harness(committed(tmp_path))
    actor(made, "writer", INIT, OK)
    _before_the_rules(monkeypatch)
    actor(made, "review", INIT, OK)
    flow(made, "review", [{"actor": "writer"}])
    monkeypatch.undo()
    error = _performed(made, "review")
    assert error.details["path"] == ["flows", "review"]
    assert "troupe config mv flows.review flows.<name>" in error.fix


def test_performing_an_actor_named_stop_is_refused_as_reserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = Harness(committed(tmp_path))
    _before_the_rules(monkeypatch)
    actor(made, "stop", INIT, OK)
    monkeypatch.undo()
    error = _performed(made, "stop")
    assert error.details["path"] == ["actors", "stop"]
    assert "stop is reserved" in error.problem


def test_a_flow_whose_step_names_an_actor_shared_with_a_role_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = Harness(committed(tmp_path))
    _before_the_rules(monkeypatch)
    actor(made, "qa", INIT, OK, roles={"qa": QA})
    flow(made, "review", [{"actor": "qa"}])
    monkeypatch.undo()
    error = _performed(made, "review")
    assert error.details["path"] == ["roles", "qa"]
