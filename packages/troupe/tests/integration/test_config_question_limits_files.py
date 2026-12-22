"""A question's time limit through config's commands and files: setting the theatre's limit, which
an ask step's deadline doesn't take its onTimeout from (spec: config, "The theatre sets a
question's default time limit"; question-timeouts design D3; step-exits design D9)."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from flowmaps import as_map
from gitrepo import Repo
from runtesting import ADA, theatre
from storetesting import git_service
from troupe.cli import main
from troupe.core.config import aggregate

ASK: dict[str, Any] = {
    "tool": "ask",
    "timeout": "1h",
    "with": {
        "headline": "Ship the writer's change to reviewers?",
        "synopsis": "writer changed the CLI's flags; see the diff.",
        "answer": {"type": "yes-no"},
    },
}


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    made = theatre(tmp_path)
    for name, value in {**made.env, **ADA}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    return made


def cli(*argv: str) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(list(argv), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue()


def _config() -> dict[str, Any]:
    code, out, err = cli("config", "get", "--json")
    assert code == 0, err
    got: dict[str, Any] = json.loads(out)
    return got


def _versions(repo: Repo) -> int:
    return len(git_service(repo).history(aggregate.STREAM))


def _set_flow(steps: list[dict[str, Any]]) -> tuple[int, str, str]:
    return cli("config", "set", f"flows.review={json.dumps(as_map(steps))}")


def test_setting_the_theatres_limit_records_it_and_writes_the_theatres_file(repo: Repo) -> None:
    code, _, err = cli("config", "set", "theatre.questions.timeout=2d")
    assert code == 0, err
    code, _, err = cli("config", "set", "theatre.questions.onTimeout=fail")
    assert code == 0, err
    assert _config()["value"]["theatre"] == {"questions": {"timeout": "2d", "onTimeout": "fail"}}
    text = (repo.path / ".troupe" / "theatre.yaml").read_text(encoding="utf-8")
    assert "timeout: 2d" in text
    assert "onTimeout: fail" in text


def test_a_theatre_timeout_of_zero_is_refused_naming_it_and_nothing_is_recorded(
    repo: Repo,
) -> None:
    before = _versions(repo)
    code, _, err = cli("config", "set", "theatre.questions.timeout=0s")
    assert code != 0
    assert "theatre.questions.timeout" in err
    assert "isn't longer than zero" in err
    assert _versions(repo) == before


def test_the_theatres_on_timeout_beside_an_ask_step_with_nothing_to_take_is_accepted(
    repo: Repo,
) -> None:
    """An ask step's deadline takes its timeout exit, whatever the theatre's onTimeout says, so
    config no longer checks that a limit taking the recommendation has one (step-exits design D9;
    the question-limits delta removes "A limit that takes a recommendation needs one")."""
    assert cli("config", "set", "theatre.questions.timeout=1h")[0] == 0
    code, _, err = cli("config", "set", "theatre.questions.onTimeout=recommendation")
    assert code == 0, err
    bare = {key: value for key, value in ASK.items() if key != "timeout"}
    code, _, err = _set_flow([bare])
    assert code == 0, err
    assert _config()["value"]["theatre"] == {
        "questions": {"timeout": "1h", "onTimeout": "recommendation"}
    }
