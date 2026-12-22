"""A question's to names any declared role, end to end through the client protocol and git: the
theatre's and an actor's questions.to and a flow's ask step, their refusals, removing a role a to
names, renames carrying every to, and merges (spec: config, "The theatre's first setting is the
role questions go to", "An actor's question settings are checked when they're set"; questions, "A
question goes to a role through config's layers", "A role a question's to names can't be removed";
config-renames, "A role's rename carries every to that names it"; questions-to-roles design D1,
D5)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from configtesting import branched, merged_feature, on
from flowmaps import as_map
from gitrepo import Repo, make_repo
from storetesting import ADA, git_service
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.errors import TroupeError

QA = "Checks behaviour before release"
ACTOR: dict[str, Any] = {
    "runner": "scripted",
    "expect": [],
    "options": {"script": {"steps": [{"exit": 0}]}},
}
SHIP: dict[str, Any] = {
    "headline": "Ship it?",
    "synopsis": "The tests pass.",
    "answer": {"type": "yes-no"},
}
THEATRE_TO = ["theatre", "questions", "to"]
WRITER_TO = ["actors", "writer", "questions", "to"]
UNDECLARED = "marker-role-zz"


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


def _config(repo: Repo) -> dict[str, Any]:
    value = _call(repo, "config-get", {}).get("value")
    return value if isinstance(value, dict) else {}


def _events(repo: Repo) -> list[Any]:
    return git_service(repo).history(aggregate.STREAM)


def _refused(
    repo: Repo, method: str, params: dict[str, Any], code: str = "config.invalid"
) -> TroupeError:
    before = len(_events(repo))
    with pytest.raises(TroupeError) as caught:
        _call(repo, method, params)
    assert len(_events(repo)) == before
    assert caught.value.code == code
    return caught.value


def _set_refused(repo: Repo, path: list[str], value: object) -> TroupeError:
    return _refused(repo, "config-set", {"operations": [{"path": path, "value": value}]})


def _declare_qa(repo: Repo) -> None:
    _set(repo, (["roles", "qa", "description"], QA))


def _flow(*to: str | None) -> dict[str, Any]:
    """A flow of one ask step for each of ``to``, in order (ids ``ask``, ``ask-2``, ...): with that
    ``to``, or none for None."""
    return as_map(
        [
            {"tool": "ask", "with": {**SHIP, **({"to": role} if role is not None else {})}}
            for role in to
        ]
    )


# Requirement: The theatre's first setting is the role questions go to


def test_the_theatre_may_send_questions_to_a_declared_role(repo: Repo) -> None:
    _declare_qa(repo)
    _set(repo, (THEATRE_TO, "qa"))
    assert _config(repo)["theatre"] == {"questions": {"to": "qa"}}


def test_a_role_can_be_declared_and_named_in_one_change(repo: Repo) -> None:
    _set(repo, (["roles", "qa", "description"], QA), (THEATRE_TO, "qa"))
    assert len(_events(repo)) == 1
    assert _config(repo)["theatre"] == {"questions": {"to": "qa"}}


def test_the_theatres_role_that_isnt_declared_is_refused_naming_the_roles_not_the_value(
    repo: Repo,
) -> None:
    _declare_qa(repo)
    error = _set_refused(repo, THEATRE_TO, UNDECLARED)
    assert error.details["path"] == THEATRE_TO
    assert error.details["rule"] == "it isn't a declared role: the roles declared are director, qa"
    assert UNDECLARED not in f"{error.problem} {error.fix}"


def test_troupe_isnt_a_role_a_question_goes_to(repo: Repo) -> None:
    error = _set_refused(repo, THEATRE_TO, "troupe")
    assert error.details["path"] == THEATRE_TO
    assert "the roles declared are director" in error.details["rule"]


# Requirement: An actor's question settings are checked when they're set


def test_an_actor_may_send_its_agents_questions_to_a_declared_role(repo: Repo) -> None:
    _declare_qa(repo)
    _set(repo, (["actors", "writer"], {**ACTOR, "questions": {"to": "qa"}}))
    assert _config(repo)["actors"]["writer"]["questions"] == {"to": "qa"}


def test_an_actors_role_that_isnt_declared_is_refused_naming_the_roles(repo: Repo) -> None:
    _set(repo, (["actors", "writer"], ACTOR))
    error = _set_refused(repo, WRITER_TO, UNDECLARED)
    assert error.details["path"] == WRITER_TO
    assert "the roles declared are director" in error.details["rule"]
    assert UNDECLARED not in f"{error.problem} {error.fix}"


# Requirement: A question goes to a role through config's layers


def test_an_ask_step_may_ask_a_declared_role_nobody_holds(repo: Repo) -> None:
    _declare_qa(repo)
    _set(repo, (["flows", "release"], _flow("qa")))
    assert _config(repo)["flows"]["release"]["steps"]["ask"]["with"]["to"] == "qa"


def test_an_ask_step_asking_a_role_that_isnt_declared_is_refused_naming_the_roles(
    repo: Repo,
) -> None:
    _declare_qa(repo)
    error = _set_refused(repo, ["flows", "release"], _flow("reviewer"))
    assert "step ask's with.to isn't a declared role" in error.problem
    assert "director, qa" in error.problem
    assert "reviewer" not in f"{error.problem} {error.fix}"


def test_a_hand_edited_flow_asking_a_role_that_isnt_declared_is_refused_at_sync(
    repo: Repo,
) -> None:
    _set(repo, (["flows", "release"], _flow("director")))
    path = repo.path / ".troupe" / "flows" / "release.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("to: director", "to: reviewer"),
        encoding="utf-8",
    )
    error = _refused(repo, "sync", {}, "config.file-invalid")
    assert ".troupe/flows/release.yaml" in error.problem
    assert "with.to isn't a declared role" in error.problem
    assert "director" in error.problem


# Requirement: A role a question's to names can't be removed


def test_unsetting_a_role_an_actor_asks_is_refused_at_the_actors_to(repo: Repo) -> None:
    _declare_qa(repo)
    _set(repo, (["actors", "writer"], {**ACTOR, "questions": {"to": "qa"}}))
    error = _refused(repo, "config-set", {"operations": [{"path": ["roles", "qa"], "unset": True}]})
    assert error.details["path"] == WRITER_TO
    assert "Set actors.writer.questions.to to one of them, or unset it" in error.fix
    assert "qa" in _config(repo)["roles"]


def test_unsetting_a_role_a_flow_asks_is_refused(repo: Repo) -> None:
    _declare_qa(repo)
    _set(repo, (["flows", "release"], _flow("qa")))
    error = _refused(repo, "config-set", {"operations": [{"path": ["roles", "qa"], "unset": True}]})
    assert "with.to isn't a declared role" in error.problem


def test_unsetting_a_role_nothing_names_is_recorded(repo: Repo) -> None:
    _declare_qa(repo)
    _call(repo, "config-set", {"operations": [{"path": ["roles", "qa"], "unset": True}]})
    assert "roles" not in _config(repo)


# Requirement: A role's rename carries every to that names it


def test_renaming_a_role_carries_the_theatres_an_actors_and_a_flows_to(repo: Repo) -> None:
    _declare_qa(repo)
    _set(
        repo,
        (THEATRE_TO, "qa"),
        (["actors", "writer"], {**ACTOR, "questions": {"to": "qa"}}),
        (["actors", "reader"], ACTOR),
        (["flows", "release"], _flow("qa", "director", None)),
    )
    result = _call(
        repo,
        "config-set",
        {"operations": [{"path": ["roles", "quality"], "renamedFrom": ["roles", "qa"]}]},
    )
    assert [entry["path"] for entry in result["entries"]] == [
        ["actors", "writer", "questions", "to"],
        ["flows", "release", "steps", "ask", "with", "to"],
        ["roles", "quality"],
        ["theatre", "questions", "to"],
    ]
    config = _config(repo)
    assert config["theatre"]["questions"]["to"] == "quality"
    assert config["actors"]["writer"]["questions"]["to"] == "quality"
    assert "questions" not in config["actors"]["reader"]
    steps = config["flows"]["release"]["steps"]
    assert {sid: step["with"].get("to") for sid, step in steps.items()} == {
        "ask": "quality",
        "ask-2": "director",
        "ask-3": None,
    }
    assert config["roles"] == {"quality": {"description": QA}}


def test_renaming_a_role_nothing_names_records_the_rename_alone(repo: Repo) -> None:
    _declare_qa(repo)
    _set(repo, (["flows", "release"], _flow("director")))
    result = _call(
        repo,
        "config-set",
        {"operations": [{"path": ["roles", "quality"], "renamedFrom": ["roles", "qa"]}]},
    )
    assert [entry["path"] for entry in result["entries"]] == [["roles", "quality"]]


def test_a_roles_file_moved_by_hand_carries_an_actors_to(repo: Repo) -> None:
    _declare_qa(repo)
    _set(repo, (["actors", "writer"], {**ACTOR, "questions": {"to": "qa"}}))
    roles = repo.path / ".troupe" / "roles"
    (roles / "qa.yaml").rename(roles / "quality.yaml")
    _call(repo, "sync", {})
    config = _config(repo)
    assert config["roles"] == {"quality": {"description": QA}}
    assert config["actors"]["writer"]["questions"]["to"] == "quality"
    writer = (repo.path / ".troupe" / "actors" / "writer.yaml").read_text(encoding="utf-8")
    assert "to: quality" in writer


# Merges: removing a role on one branch while another names it


@pytest.fixture
def branches(tmp_path: Path) -> Repo:
    made = make_repo(tmp_path)
    branched(made, [(["roles", "qa", "description"], QA), (["actors", "writer"], ACTOR)])
    return made


def test_a_branch_removing_a_role_the_other_asks_conflicts(branches: Repo) -> None:
    from troupe.core.config.changes import UNSET

    on(branches, "feature", [(WRITER_TO, "qa")])
    on(branches, "main", [(["roles", "qa"], UNSET)])
    merged = merged_feature(branches)
    assert len(merged.conflicts) == 1


def _renamed_against_asking(branches: Repo) -> None:
    """feature names qa in the writer's to, and main renames qa to quality: each branch's own
    config is valid. Asserted outside the xfail below, so a broken setup can't satisfy it."""
    on(branches, "feature", [(WRITER_TO, "qa")])
    assert _config(branches)["actors"]["writer"]["questions"]["to"] == "qa"
    branches.git("switch", "-q", "main")
    _call(
        branches,
        "config-set",
        {"operations": [{"path": ["roles", "quality"], "renamedFrom": ["roles", "qa"]}]},
    )
    branches.commit_all("config: rename roles.qa")
    assert _config(branches)["roles"] == {"quality": {"description": QA}}


def test_a_branch_renaming_a_role_and_one_asking_it_are_each_valid(branches: Repo) -> None:
    _renamed_against_asking(branches)


def test_a_branch_renaming_a_role_the_other_asks_conflicts(branches: Repo) -> None:
    _renamed_against_asking(branches)
    assert len(merged_feature(branches).conflicts) == 1
