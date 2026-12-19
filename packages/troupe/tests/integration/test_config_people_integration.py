"""People in config end to end, through the client protocol and git: declaring one, the email and
role refusals, the notice for a person with no emails, renames, hand edits and merges (spec: people;
config-files, "Person files are a known kind"; config-renames, "Only a whole actor, runtime, flow,
role or person can be renamed", "A role's rename carries the people who hold it"; people-config
design D3, D4, D5, D6)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configtesting import branched, merged_feature, on
from gitrepo import Repo, make_repo
from storetesting import ADA, git_service
from troupe.core import people
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.config.changes import Rename
from troupe.core.errors import TroupeError

QA = {"description": "Checks behaviour before release"}
SAM = {"emails": ["sam@example.com"], "roles": ["qa"]}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = make_repo(tmp_path, "theatre")
    (made.path / ".troupe").mkdir()
    return made


def _call(repo: Repo, method: str, params: dict[str, Any]) -> Any:  # noqa: ANN401
    session = Session(theatre=repo.path, env=dict(ADA))
    return asyncio.run(call(method, params, session, lambda _: None))


def _set(repo: Repo, *operations: tuple[list[str], object], **fields: Any) -> Any:  # noqa: ANN401
    ops = [{"path": path, "value": value} for path, value in operations]
    return _call(repo, "config-set", {"operations": ops, **fields})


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


def _codes(result: Any) -> list[str]:  # noqa: ANN401
    return [notice["code"] for notice in result["notices"]]


# Requirement: A person is declared in config by a handle


def test_declaring_a_person_records_one_change_and_writes_their_file(repo: Repo) -> None:
    _set(repo, (["roles", "qa"], QA))
    _set(repo, (["people", "sam", "emails"], SAM["emails"]), (["people", "sam", "roles"], ["qa"]))
    assert len(_events(repo)) == 2
    assert _config(repo)["people"] == {"sam": SAM}
    text = _file(repo, "people/sam.yaml").read_text(encoding="utf-8")
    assert text.endswith("emails:\n  - sam@example.com\nroles:\n  - qa\n")


# Requirement: Only an email identifies a person


def test_a_bare_name_is_refused_naming_it_and_records_nothing(repo: Repo) -> None:
    error = _set_refused(repo, ["people", "ada", "emails"], ["ada"])
    assert error.code == "config.invalid"
    assert error.details["path"] == ["people", "ada", "emails"]
    assert error.details["rule"].startswith("ada isn't an email")
    assert not _file(repo, "people").exists()


def test_a_hand_written_person_file_with_a_bare_name_is_refused_naming_the_file(
    repo: Repo,
) -> None:
    _file(repo, "people").mkdir()
    _file(repo, "people/ada.yaml").write_text("emails: [ada]\n", encoding="utf-8")
    error = _refused(repo, "sync", {})
    assert ".troupe/people/ada.yaml" in error.problem
    assert "people.ada.emails" in error.problem
    assert "ada isn't an email" in error.problem


# Requirement: An email belongs to one person


def test_an_email_another_person_lists_is_refused_naming_both(repo: Repo) -> None:
    _set(repo, (["people", "ada", "emails"], ["ada@example.com"]))
    error = _set_refused(repo, ["people", "sam", "emails"], ["Ada@Example.com"])
    assert error.details["path"] == ["people", "sam", "emails"]
    assert "Ada@Example.com is already ada's" in error.problem
    assert "ada and sam can't both list it" in error.problem


# Requirement: A person with no emails is told they can't be matched


def test_a_person_with_only_roles_is_recorded_with_a_notice_naming_them(repo: Repo) -> None:
    result = _set(repo, (["people", "lee", "roles"], ["director"]))
    assert result["change"] is not None
    [notice] = [n for n in result["notices"] if n["code"] == "config.person-unmatched"]
    assert notice["details"] == {"person": "lee"}


def test_a_rehearsal_gives_the_same_notice(repo: Repo) -> None:
    result = _set(repo, (["people", "lee", "roles"], ["director"]), rehearse=True)
    assert "config.person-unmatched" in _codes(result)
    assert _events(repo) == []


def test_a_change_to_someone_else_sends_no_notice(repo: Repo) -> None:
    _set(repo, (["people", "lee", "roles"], ["director"]))
    result = _set(repo, (["people", "sam", "emails"], ["sam@example.com"]))
    assert "config.person-unmatched" not in _codes(result)


def test_a_hand_written_person_file_with_no_emails_is_swept_with_the_notice(repo: Repo) -> None:
    _file(repo, "people").mkdir()
    _file(repo, "people/zed.yaml").write_text("roles: [director]\n", encoding="utf-8")
    result = _call(repo, "sync", {})
    assert "config.person-unmatched" in _codes(result)
    assert _config(repo)["people"] == {"zed": {"roles": ["director"]}}


# Requirement: A person's roles are declared roles


def test_an_undeclared_role_is_refused_naming_the_declared_roles(repo: Repo) -> None:
    _set(repo, (["roles", "qa"], QA))
    error = _set_refused(repo, ["people", "sam", "roles"], ["ops"])
    assert error.details["path"] == ["people", "sam", "roles"]
    assert "ops isn't a declared role (the roles are: director, qa)" in error.problem


def test_removing_a_role_someone_holds_is_refused_naming_their_roles(repo: Repo) -> None:
    _set(repo, (["roles", "qa"], QA))
    _set(repo, (["people", "sam"], SAM))
    error = _refused(repo, "config-set", {"operations": [{"path": ["roles", "qa"], "unset": True}]})
    assert error.details["path"] == ["people", "sam", "roles"]
    assert _config(repo)["roles"] == {"qa": QA}


# Requirement: Roles are advisory


def test_removing_a_roles_last_holder_is_recorded_and_the_role_stays(repo: Repo) -> None:
    _set(repo, (["roles", "qa"], QA))
    _set(repo, (["people", "sam"], SAM))
    _call(repo, "config-set", {"operations": [{"path": ["people", "sam"], "unset": True}]})
    assert _config(repo)["roles"] == {"qa": QA}
    assert "people" not in _config(repo)
    assert not _file(repo, "people/sam.yaml").exists()


# Requirement: Person files are a known kind


def test_a_hand_written_person_file_is_recorded_as_an_unknown_authors_change(repo: Repo) -> None:
    _file(repo, "people").mkdir()
    _file(repo, "people/sam.yaml").write_text("emails: [sam@example.com]\n", encoding="utf-8")
    _call(repo, "sync", {})
    [event] = _events(repo)
    assert event.lineage["actor"]["kind"] == "unknown"
    assert _config(repo)["people"] == {"sam": {"emails": ["sam@example.com"]}}


def test_a_person_moved_by_hand_is_recorded_as_a_rename(repo: Repo) -> None:
    _set(repo, (["people", "ada", "emails"], ["ada@example.com"]))
    _file(repo, "people/ada.yaml").rename(_file(repo, "people/ada-l.yaml"))
    result = _call(repo, "sync", {})
    notice = result["notices"][0]
    assert notice["code"] == "config.hand-move-recorded"
    assert (notice["details"]["from"], notice["details"]["to"]) == ("people.ada", "people.ada-l")
    assert _config(repo)["people"] == {"ada-l": {"emails": ["ada@example.com"]}}


# Requirement: Only a whole actor, runtime, flow, role or person can be renamed


def test_renaming_a_person_moves_their_values_and_file(repo: Repo) -> None:
    _set(repo, (["people", "ada", "emails"], ["ada@example.com"]))
    _mv(repo, ["people", "ada"], ["people", "ada-l"])
    assert _config(repo)["people"] == {"ada-l": {"emails": ["ada@example.com"]}}
    assert _file(repo, "people/ada-l.yaml").is_file()
    assert not _file(repo, "people/ada.yaml").exists()


# Requirement: A role's rename carries the people who hold it


def test_renaming_a_role_rewrites_its_holders_files(repo: Repo) -> None:
    _set(repo, (["roles", "qa"], QA))
    _set(repo, (["people", "sam"], SAM), (["people", "ada", "roles"], ["director", "qa"]))
    _mv(repo, ["roles", "qa"], ["roles", "quality"])
    config = _config(repo)
    assert config["people"]["sam"]["roles"] == ["quality"]
    assert config["people"]["ada"]["roles"] == ["director", "quality"]
    assert people.holders(config, "quality") == ("ada", "sam")
    text = _file(repo, "people/ada.yaml").read_text(encoding="utf-8")
    assert text.endswith("roles:\n  - director\n  - quality\n")


# Merges


@pytest.fixture
def branches(tmp_path: Path) -> Repo:
    made = make_repo(tmp_path)
    branched(
        made,
        [(["roles", "qa"], QA), (["people", "ada", "emails"], ["ada@example.com"])],
    )
    return made


def test_a_merge_giving_two_people_one_email_is_a_conflict_on_the_later(branches: Repo) -> None:
    on(branches, "feature", [(["people", "sam", "emails"], ["kim@example.com"])])
    on(branches, "main", [(["people", "lee", "emails"], ["Kim@example.com"])])
    merged = merged_feature(branches)
    [conflict] = merged.conflicts
    assert conflict.paths == (("people", "sam"),)
    assert conflict.rule is not None
    assert conflict.rule.startswith("kim@example.com is already lee's")
    assert len(conflict.changes) == 2


def test_emails_set_on_a_branch_that_didnt_rename_the_person_follow_the_rename(
    branches: Repo,
) -> None:
    on(branches, "feature", [(["people", "ada-l"], Rename(("people", "ada")))])
    on(branches, "main", [(["people", "ada", "emails"], ["ada@another.org"])])
    merged = merged_feature(branches)
    assert merged.conflicts == ()
    assert merged.config["people"] == {"ada-l": {"emails": ["ada@another.org"]}}


@pytest.mark.xfail(
    strict=True,
    reason="#855: a rename isn't a write, so merge doesn't count its line as touching the old name",
)
def test_a_holder_added_on_a_branch_that_didnt_rename_the_role_is_a_conflict(
    branches: Repo,
) -> None:
    on(branches, "feature", [(["roles", "quality"], Rename(("roles", "qa")))])
    on(branches, "main", [(["people", "sam", "roles"], ["qa"])])
    merged = merged_feature(branches)
    [conflict] = merged.conflicts
    assert conflict.paths == (("people", "sam"),)
    assert conflict.rule == "qa isn't a declared role (the roles are: director, quality)"
    assert len(conflict.changes) == 2  # the holder's line and the rename's line
