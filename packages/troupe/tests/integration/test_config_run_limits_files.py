"""Run limits through config's commands and files: setting an actor's and the theatre's ``runs``,
refusing a malformed one with nothing recorded, and refusing it when it's swept from a hand edit
(spec: config, "The theatre, an actor and a flow's actor step take run limits"; run-limits, "A
malformed run limit is refused, never a fall-through", "The cancel grace has a floor",
"Perform's timeout is a parameter of the command")."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from gitrepo import Repo
from runtesting import ADA, theatre
from storetesting import git_service, snapshot
from troupe.cli import main
from troupe.core.config import aggregate
from troupe.core.exit_codes import ExitCode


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


def _coder() -> None:
    code, _, err = cli(
        "config",
        "set",
        "actors.coder.runner=scripted",
        'actors.coder.options={"script": {"steps": [{"exit": 0}]}}',
        "actors.coder.expect=[]",
    )
    assert code == 0, err


def test_setting_an_actors_run_timeout_records_it_and_writes_the_actors_file(repo: Repo) -> None:
    _coder()
    code, _, err = cli("config", "set", "actors.coder.runs.timeout=3h")
    assert code == 0, err
    assert _config()["value"]["actors"]["coder"]["runs"] == {"timeout": "3h"}
    text = (repo.path / ".troupe" / "actors" / "coder.yaml").read_text(encoding="utf-8")
    assert "timeout: 3h" in text


def test_setting_the_theatres_transcript_limit_records_it(repo: Repo) -> None:
    code, _, err = cli("config", "set", "theatre.runs.transcriptMax=2GiB")
    assert code == 0, err
    assert _config()["value"]["theatre"] == {"runs": {"transcriptMax": "2GiB"}}


def test_a_malformed_run_timeout_is_refused_naming_its_path_and_nothing_is_recorded(
    repo: Repo,
) -> None:
    _coder()
    before = _versions(repo)
    code, _, err = cli("config", "set", "actors.coder.runs.timeout=3hours")
    assert code != 0
    assert "actors.coder.runs.timeout" in err
    assert "1h30m" in err
    assert "3hours" not in err
    assert _versions(repo) == before


def test_a_cancel_grace_below_the_floor_is_refused_and_nothing_is_recorded(repo: Repo) -> None:
    _coder()
    before = _versions(repo)
    code, _, err = cli("config", "set", "actors.coder.runs.cancelGrace=5s")
    assert code != 0
    assert "actors.coder.runs.cancelGrace" in err
    assert "below the floor of 10s" in err
    assert _versions(repo) == before


def test_a_field_runs_doesnt_take_is_refused_listing_the_fields(repo: Repo) -> None:
    code, _, err = cli("config", "set", "--json", 'theatre.runs.maxTimeout="2h"')
    assert code != 0
    assert "theatre.runs.maxTimeout" in err
    assert "runs takes timeout, startTimeout" in err


def test_a_hand_edited_malformed_run_limit_is_refused_when_swept(repo: Repo) -> None:
    _coder()
    assert cli("config", "set", "actors.coder.runs.timeout=3h")[0] == 0
    before = _versions(repo)
    path = repo.path / ".troupe" / "actors" / "coder.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("timeout: 3h", "timeout: soon"),
        encoding="utf-8",
    )
    code, _, err = cli("config", "get", "--json")
    assert code != 0
    assert "actors.coder.runs.timeout" in err
    assert "isn't a duration" in err
    assert _versions(repo) == before


# spec: run-limits, "Perform's timeout is a parameter of the command"


@pytest.mark.parametrize(
    "asked",
    [("--timeout", "3hours"), ("--timeout", "0s", "--rehearse")],
    ids=["perform", "rehearse"],
)
def test_perform_refuses_a_timeout_that_isnt_a_duration_and_records_nothing(
    repo: Repo, asked: tuple[str, ...]
) -> None:
    _coder()
    before = snapshot(repo.path / ".troupe")
    code, _, err = cli("perform", "coder", *asked)
    assert code == ExitCode.USAGE
    assert "--timeout" in err
    assert "1h30m" in err
    assert snapshot(repo.path / ".troupe") == before
