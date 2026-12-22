"""The pausing tools an actor, or a flow's actor step, is offered mid-step, set on the command line
(spec: actors, "An actor lists the pausing tools it's offered mid-step", "An actor's tools list is
checked when it's set"; flows, "An actor step can list the tools it's offered mid-step", "Flow steps
use every tool, whatever an actor lists"; runner-resume design D3)."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from flowmaps import as_map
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
    for actor in ("tester", "writer"):
        code, _, err = cli(
            "config",
            "set",
            f"actors.{actor}.runner=scripted",
            f"actors.{actor}.expect=[]",
            f"actors.{actor}.options.script.steps={STEPS}",
        )
        assert code == 0, err
    return made


def _file(repo: Repo, kind: str, name: str) -> Path:
    return repo.path / ".troupe" / kind / f"{name}.yaml"


def _get(path: str) -> object:
    code, out, _ = cli("config", "get", path, "--json")
    assert code == 0
    return json.loads(out).get("value")


# Requirement: An actor lists the pausing tools it's offered mid-step


def test_a_tester_that_can_wait_has_its_tools_recorded_and_written(repo: Repo) -> None:
    code, _, err = cli("config", "set", 'actors.tester.tools=["wait"]')
    assert code == 0, err
    assert _get("actors.tester.tools") == ["wait"]
    assert "tools:" in _file(repo, "actors", "tester").read_text(encoding="utf-8")


def test_a_writer_that_can_wait_for_its_pull_request(repo: Repo) -> None:
    code, _, err = cli("config", "set", 'actors.writer.tools=["wait-for"]')
    assert code == 0, err
    assert _get("actors.writer.tools") == ["wait-for"]


def test_both_tools_that_can_be_called_mid_step_can_be_listed(repo: Repo) -> None:
    code, _, err = cli("config", "set", 'actors.tester.tools=["wait-until", "wait"]')
    assert code == 0, err
    assert _get("actors.tester.tools") == ["wait-until", "wait"]


# Requirement: An actor's tools list is checked against the tools an agent can call


@pytest.mark.parametrize(
    ("value", "said"),
    [
        (
            '["run"]',
            "no tool named run; tools an agent can be offered are wait, wait-until, ask, wait-for",
        ),
        ('["wait", "wait"]', "wait is listed twice"),
    ],
    ids=["a tool troupe doesn't have", "listed twice"],
)
def test_a_tools_list_that_breaks_a_rule_is_refused_naming_the_path(
    repo: Repo, value: str, said: str
) -> None:
    before = _file(repo, "actors", "tester").read_bytes()
    code, _, err = cli("config", "set", f"actors.tester.tools={value}")
    assert code == 1
    assert "actors.tester.tools" in err
    assert said in err
    assert _file(repo, "actors", "tester").read_bytes() == before
    assert _get("actors.tester.tools") is None


@pytest.mark.parametrize("value", ['["API KEY sk-123"]', "[1]", '[{"name": "wait"}]'])
def test_an_entry_that_isnt_a_tools_name_is_refused_without_repeating_it(
    repo: Repo, value: str
) -> None:
    code, _, err = cli("config", "set", f"actors.tester.tools={value}")
    assert code == 1
    assert "actors.tester.tools" in err
    assert (
        "an entry isn't a tool's name; tools an agent can be offered are wait, wait-until, ask, "
        "wait-for" in err
    )
    assert "sk-123" not in err
    assert _get("actors.tester.tools") is None


def test_tools_that_arent_a_list_are_refused_by_the_schema(repo: Repo) -> None:
    code, _, err = cli("config", "set", "actors.tester.tools=wait")
    assert code == 1
    assert "actors.tester.tools" in err
    assert _get("actors.tester.tools") is None


# Requirement: An actor step can list the tools it's offered mid-step


def test_a_step_that_adds_wait_is_set(repo: Repo) -> None:
    steps = [{"actor": "writer", "tools": ["wait"]}]
    code, _, err = cli("config", "set", f"flows.review={json.dumps(as_map(steps))}")
    assert code == 0, err
    assert _get("flows.review") == as_map(steps)
    assert "tools:" in _file(repo, "flows", "review").read_text(encoding="utf-8")


def test_a_step_that_takes_the_actors_tools_away_is_set(repo: Repo) -> None:
    assert cli("config", "set", 'actors.tester.tools=["wait"]')[0] == 0
    steps = [{"actor": "tester", "tools": []}]
    code, _, err = cli("config", "set", f"flows.review={json.dumps(as_map(steps))}")
    assert code == 0, err
    assert _get("flows.review") == as_map(steps)


def test_an_actor_steps_tools_are_checked_as_an_actors_are(repo: Repo) -> None:
    steps = [{"actor": "writer", "tools": ["wait", "run", "wait"]}]
    code, _, err = cli("config", "set", f"flows.review={json.dumps(as_map(steps))}")
    assert code == 1
    assert "flows.review.steps.writer.tools" in err
    assert (
        "step writer's tools: no tool named run; tools an agent can be offered are wait, "
        "wait-until, ask, wait-for" in err
    )
    assert (
        "(1 more)" in err
    )  # wait listed twice: config names the first problem and counts the rest
    assert (
        "Give step writer's tools only tools from wait, wait-until, ask, wait-for, each once."
        in err
    )
    assert _get("flows.review") is None


def test_a_tool_step_with_tools_is_refused_saying_a_tool_step_takes_none(repo: Repo) -> None:
    steps = [{"tool": "wait", "with": {"for": "10m"}, "tools": ["wait"]}]
    code, _, err = cli("config", "set", f"flows.review={json.dumps(as_map(steps))}")
    assert code == 1
    assert "step wait is a tool step with tools: a tool step takes no tools" in err
    assert _get("flows.review") is None


# Requirement: Flow steps use every tool, whatever an actor lists


def test_a_wait_step_between_actors_that_list_nothing_is_set(repo: Repo) -> None:
    steps: list[dict[str, Any]] = [
        {"actor": "writer"},
        {"tool": "wait", "with": {"for": "10m"}},
        {"actor": "tester"},
    ]
    code, _, err = cli("config", "set", f"flows.review={json.dumps(as_map(steps))}")
    assert code == 0, err
    assert _get("flows.review") == as_map(steps)
