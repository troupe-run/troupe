"""Roles in config end to end, through the client protocol and git: declaring one, its refusals,
renames, hand edits and merges (spec: roles; config-files, "Role files are a known kind";
config-renames, "Only a whole actor, runtime, flow, role or person can be renamed", "The built-in
director's name is never renamed to or from"; config-hand-edits, "A role's file moved by hand is
renamed like any entity's"; roles-config design D3, D5, D6, D7)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configtesting import branched, merged_feature, on
from gitrepo import Repo, make_repo
from storetesting import ADA, git_service
from troupe.core import roles
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.config.changes import Rename
from troupe.core.errors import TroupeError

QA = {"description": "Checks behaviour before release"}
DESCRIPTION = ["roles", "qa", "description"]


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


def _unset(repo: Repo, path: list[str]) -> Any:  # noqa: ANN401
    return _call(repo, "config-set", {"operations": [{"path": path, "unset": True}]})


def _mv(repo: Repo, old: list[str], new: list[str]) -> Any:  # noqa: ANN401
    return _call(repo, "config-set", {"operations": [{"path": new, "renamedFrom": old}]})


def _config(repo: Repo) -> dict[str, Any]:
    value = _call(repo, "config-get", {}).get("value")
    return value if isinstance(value, dict) else {}


def _events(repo: Repo) -> list[Any]:
    return git_service(repo).history(aggregate.STREAM)


def _file(repo: Repo, path: str) -> Path:
    return repo.path / ".troupe" / path


def _refused(repo: Repo, method: str, params: dict[str, Any]) -> TroupeError:
    before = len(_events(repo))
    with pytest.raises(TroupeError) as caught:
        _call(repo, method, params)
    assert len(_events(repo)) == before
    return caught.value


def _set_refused(repo: Repo, path: list[str], value: object) -> TroupeError:
    return _refused(repo, "config-set", {"operations": [{"path": path, "value": value}]})


# Requirement: A role is declared in config with a description


def test_declaring_a_role_records_one_change_and_writes_its_file(repo: Repo) -> None:
    _set(repo, DESCRIPTION, QA["description"])
    assert len(_events(repo)) == 1
    assert _config(repo)["roles"] == {"qa": QA}
    assert "description: Checks behaviour before release\n" in _file(
        repo, "roles/qa.yaml"
    ).read_text(encoding="utf-8")


# Requirement: A role without a description is refused


def test_a_blank_description_is_refused_naming_its_path_and_records_nothing(repo: Repo) -> None:
    error = _set_refused(repo, DESCRIPTION, "   ")
    assert error.code == "config.invalid"
    assert error.details["path"] == DESCRIPTION
    assert error.details["rule"] == "a role needs a description of what it's for in this theatre"
    assert not _file(repo, "roles").exists()


def test_a_role_set_whole_without_a_description_is_refused_never_repeating_its_field(
    repo: Repo,
) -> None:
    error = _set_refused(repo, ["roles", "qa"], {"summary": "Checks behaviour"})
    assert error.details["path"] == ["roles", "qa"]
    assert "summary" not in error.problem
    assert "(1 more)" in error.problem


def test_a_hand_written_role_file_with_no_description_is_refused_naming_the_file(
    repo: Repo,
) -> None:
    _file(repo, "roles").mkdir()
    _file(repo, "roles/qa.yaml").write_text("summary: Checks behaviour\n", encoding="utf-8")
    error = _refused(repo, "sync", {})
    assert ".troupe/roles/qa.yaml" in error.problem
    assert "roles.qa.description" in error.problem


# Requirement: A role's shape doesn't say who can hold it


def test_a_field_saying_who_holds_a_role_is_refused(repo: Repo) -> None:
    _set(repo, DESCRIPTION, QA["description"])
    error = _set_refused(repo, ["roles", "qa", "holders"], ["sam"])
    assert error.details["path"] == ["roles", "qa", "holders"]
    assert "the role schema doesn't define it" in error.problem


# Requirement: director is built in


def test_overriding_and_unsetting_directors_description(repo: Repo) -> None:
    _set(repo, ["roles", "director", "description"], "Signs off each release")
    assert roles.declared(_config(repo))["director"].description == "Signs off each release"
    assert _file(repo, "roles/director.yaml").is_file()
    _unset(repo, ["roles", "director"])
    assert roles.declared(_config(repo))["director"].description == roles.BUILT_IN["director"]
    assert not _file(repo, "roles/director.yaml").exists()


# Requirement: troupe is reserved


def test_declaring_troupe_is_refused_and_records_nothing(repo: Repo) -> None:
    error = _set_refused(repo, ["roles", "troupe", "description"], "Automatic checks")
    assert error.details["path"] == ["roles", "troupe"]
    assert "troupe's own automatic approver" in error.problem


def test_troupe_from_inside_a_value_is_refused_naming_roles(repo: Repo) -> None:
    error = _set_refused(repo, ["roles"], {"troupe": QA})
    assert error.details["path"] == ["roles"]


# Requirement: Role files are a known kind


def test_a_hand_written_role_file_is_recorded_as_an_unknown_authors_change(repo: Repo) -> None:
    _file(repo, "roles").mkdir()
    _file(repo, "roles/ops.yaml").write_text("description: Runs the deploys\n", encoding="utf-8")
    _call(repo, "sync", {})
    [event] = _events(repo)
    assert event.lineage["actor"]["kind"] == "unknown"
    assert _config(repo)["roles"] == {"ops": {"description": "Runs the deploys"}}


# Requirement: Only a whole actor, runtime, flow, role or person can be renamed


def test_renaming_a_role_moves_its_description_and_file(repo: Repo) -> None:
    _set(repo, DESCRIPTION, QA["description"])
    _mv(repo, ["roles", "qa"], ["roles", "quality"])
    assert _config(repo)["roles"] == {"quality": QA}
    assert _file(repo, "roles/quality.yaml").is_file()
    assert not _file(repo, "roles/qa.yaml").exists()


def test_renaming_a_role_to_troupe_is_refused_as_reserved(repo: Repo) -> None:
    _set(repo, DESCRIPTION, QA["description"])
    error = _refused(
        repo,
        "config-set",
        {"operations": [{"path": ["roles", "troupe"], "renamedFrom": ["roles", "qa"]}]},
    )
    assert error.details["path"] == ["roles", "troupe"]
    assert "reserved" in error.problem


# Requirement: The built-in director's name is never renamed to or from


@pytest.mark.parametrize(
    ("old", "new"),
    [
        pytest.param("director", "lead", id="from director"),
        pytest.param("qa", "director", id="onto"),
    ],
)
def test_renaming_to_or_from_director_is_refused(repo: Repo, old: str, new: str) -> None:
    _set(repo, ["roles", old, "description"], "Signs off")
    error = _refused(
        repo,
        "config-set",
        {"operations": [{"path": ["roles", new], "renamedFrom": ["roles", old]}]},
    )
    assert error.code == "config.move-built-in"
    assert error.details["role"] == "director"


# Requirement: A role's file moved by hand is renamed like any entity's


def test_a_role_moved_by_hand_is_recorded_as_a_rename(repo: Repo) -> None:
    _set(repo, ["roles", "qa"], QA)
    _file(repo, "roles/qa.yaml").rename(_file(repo, "roles/quality.yaml"))
    result = _call(repo, "sync", {})
    notice = result["notices"][0]
    assert notice["code"] == "config.hand-move-recorded"
    assert (notice["details"]["from"], notice["details"]["to"]) == ("roles.qa", "roles.quality")
    assert _config(repo)["roles"] == {"quality": QA}


def test_directors_file_moved_by_hand_is_a_removal_and_an_addition(repo: Repo) -> None:
    _set(repo, ["roles", "director", "description"], "Signs off")
    _file(repo, "roles/director.yaml").rename(_file(repo, "roles/lead.yaml"))
    result = _call(repo, "sync", {})
    [notice] = [n for n in result["notices"] if n["code"] == "config.move-not-detected"]
    assert notice["details"]["reason"] == "built-in"
    assert _config(repo)["roles"] == {"lead": {"description": "Signs off"}}


# Requirement: The declared roles are director and every role config declares (merges)


@pytest.fixture
def branches(tmp_path: Path) -> Repo:
    made = make_repo(tmp_path)
    branched(made, [(DESCRIPTION, QA["description"])])
    return made


def test_a_role_declared_on_each_branch_merges_with_no_conflict(branches: Repo) -> None:
    on(branches, "feature", [(["roles", "ops", "description"], "Runs the deploys")])
    on(branches, "main", [(["roles", "auditor", "description"], "Reads the books")])
    merged = merged_feature(branches)
    assert merged.conflicts == ()
    assert roles.names(merged.config) == ("auditor", "director", "ops", "qa")


def test_a_description_set_on_a_branch_that_didnt_rename_follows_the_rename(
    branches: Repo,
) -> None:
    on(branches, "feature", [(["roles", "quality"], Rename(("roles", "qa")))])
    on(branches, "main", [(DESCRIPTION, "Checks every release")])
    merged = merged_feature(branches)
    assert merged.conflicts == ()
    assert merged.config["roles"] == {"quality": {"description": "Checks every release"}}


def test_two_branches_giving_a_role_different_descriptions_conflict(branches: Repo) -> None:
    on(branches, "feature", [(DESCRIPTION, "Checks every release")])
    on(branches, "main", [(DESCRIPTION, "Checks the release notes")])
    merged = merged_feature(branches)
    assert len(merged.conflicts) == 1
