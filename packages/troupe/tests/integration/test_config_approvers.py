"""An actor's approvers, set on the command line and by hand (spec: actors, "An actor's approvers
name troupe and declared roles", "An approver's name has a role's shape", "An approvers list ends in
a role other than troupe", "An approvers list names one role other than troupe", "An actor that
works in place has no approvers"; manual-gates design D5; gates-to-roles design D1, D2)."""

import io
import json
from pathlib import Path

import pytest

from gitrepo import Repo
from runtesting import ADA, theatre
from troupe.cli import main

STEPS = '[{"exit": 0}]'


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
    code, _, err = cli(
        "config",
        "set",
        "actors.tester.runner=scripted",
        'actors.tester.effects.write=["out/**"]',
        'actors.tester.expect=["out/hello.txt"]',
        f"actors.tester.options.script.steps={STEPS}",
    )
    assert code == 0, err
    return made


def _actor_file(repo: Repo) -> Path:
    return repo.path / ".troupe" / "actors" / "tester.yaml"


def _get(path: str) -> object:
    code, out, _ = cli("config", "get", path, "--json")
    assert code == 0
    return json.loads(out).get("value")


def _declare_qa() -> None:
    code, _, err = cli("config", "set", "roles.qa.description=Checks behaviour before release")
    assert code == 0, err


def test_an_actor_whose_runs_wait_for_a_role_is_recorded_and_written(repo: Repo) -> None:
    code, _, err = cli("config", "set", 'actors.tester.approvers=["director"]')
    assert code == 0, err
    assert _get("actors.tester.approvers") == ["director"]
    assert "approvers:" in _actor_file(repo).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("value", "said"),
    [
        ('["troupe"]', "the last approver must be a role other than troupe, such as director"),
        ('["director", "troupe"]', "troupe can come only first"),
        ('["director", "director"]', "director is named more than once"),
        ("[]", "unset approvers to get the default"),
    ],
    ids=["troupe alone", "troupe after another role", "a role twice", "empty"],
)
def test_an_approvers_list_that_breaks_a_rule_is_refused_naming_the_path(
    repo: Repo, value: str, said: str
) -> None:
    before = _actor_file(repo).read_bytes()
    code, _, err = cli("config", "set", f"actors.tester.approvers={value}")
    assert code == 1
    assert "actors.tester.approvers" in err
    assert said in err
    assert _actor_file(repo).read_bytes() == before
    assert _get("actors.tester.approvers") is None


def test_a_declared_role_is_recorded_after_troupe(repo: Repo) -> None:
    _declare_qa()
    code, _, err = cli("config", "set", 'actors.tester.approvers=["troupe","qa"]')
    assert code == 0, err
    assert _get("actors.tester.approvers") == ["troupe", "qa"]


def test_a_declared_role_nobody_holds_is_recorded_alone(repo: Repo) -> None:
    # Nobody holds qa: roles are advisory, so nothing is refused for it.
    _declare_qa()
    code, _, err = cli("config", "set", 'actors.tester.approvers=["qa"]')
    assert code == 0, err
    assert _get("actors.tester.approvers") == ["qa"]


def test_a_role_that_isnt_declared_is_refused_naming_it_and_the_declared_roles(repo: Repo) -> None:
    _declare_qa()
    before = _actor_file(repo).read_bytes()
    code, _, err = cli("config", "set", 'actors.tester.approvers=["reviewer"]')
    assert code == 1
    assert "actors.tester.approvers" in err
    assert "reviewer isn't a declared role: the roles are director and qa" in err
    assert _actor_file(repo).read_bytes() == before
    assert _get("actors.tester.approvers") is None


def test_removing_a_role_an_actor_names_is_refused_naming_the_actors_approvers(repo: Repo) -> None:
    _declare_qa()
    assert cli("config", "set", 'actors.tester.approvers=["troupe","qa"]')[0] == 0
    code, _, err = cli("config", "unset", "roles.qa")
    assert code == 1
    assert "actors.tester.approvers" in err
    assert "qa isn't a declared role" in err
    assert _get("roles.qa.description") == "Checks behaviour before release"


def test_a_name_without_a_roles_shape_is_refused_without_repeating_it(repo: Repo) -> None:
    code, _, err = cli("config", "set", 'actors.tester.approvers=["Q A"]')
    assert code == 1
    assert "actors.tester.approvers" in err
    assert "Q A" not in err


def test_two_roles_after_troupe_are_refused_keeping_the_first(repo: Repo) -> None:
    _declare_qa()
    code, _, err = cli("config", "set", 'actors.tester.approvers=["troupe","qa","director"]')
    assert code == 1
    assert "actors.tester.approvers" in err
    assert (
        "only one role after troupe can be reached until approvals can time out: use [troupe, qa]"
        in err
    )
    assert "#" not in err
    assert _get("actors.tester.approvers") is None


def test_two_roles_without_troupe_are_refused_keeping_the_first(repo: Repo) -> None:
    _declare_qa()
    code, _, err = cli("config", "set", 'actors.tester.approvers=["qa","director"]')
    assert code == 1
    assert "only one role can be reached until approvals can time out: use [qa]" in err


def test_renaming_a_role_carries_the_approvers_that_name_it(repo: Repo) -> None:
    # spec: config-renames, "A role's rename carries the approvers that name it"
    _declare_qa()
    assert cli("config", "set", 'actors.tester.approvers=["troupe","qa"]')[0] == 0
    code, _, err = cli("config", "mv", "roles.qa", "roles.quality")
    assert code == 0, err
    assert _get("actors.tester.approvers") == ["troupe", "quality"]
    assert "quality" in _actor_file(repo).read_text(encoding="utf-8")


def test_approvers_on_an_actor_that_works_in_the_theatre_are_refused_naming_both_paths(
    repo: Repo,
) -> None:
    assert cli("config", "set", "actors.tester.workspace=theatre")[0] == 0
    code, _, err = cli("config", "set", 'actors.tester.approvers=["director"]')
    assert code == 1
    assert "actors.tester.approvers" in err
    assert "actors.tester.workspace" in err
    assert _get("actors.tester.approvers") is None


def test_a_hand_edit_to_troupe_alone_is_refused_by_the_sweep_and_records_nothing(
    repo: Repo,
) -> None:
    path = _actor_file(repo)
    path.write_text(path.read_text(encoding="utf-8") + "approvers: [troupe]\n", encoding="utf-8")
    code, _, err = cli("config", "get", "actors.tester", "--json")
    assert code == 1
    assert "actors/tester.yaml" in err
    assert "the last approver must be a role other than troupe" in err
    path.write_text(path.read_text(encoding="utf-8").replace("approvers: [troupe]\n", ""))
    assert _get("actors.tester.approvers") is None
