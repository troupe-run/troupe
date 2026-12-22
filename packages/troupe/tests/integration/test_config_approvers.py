"""An actor's approvers are refused, end to end through the client protocol, the CLI and git: set
on the command line, written by hand, recorded before the rule and then changed or performed
(spec: actors, "An actor has no approvers"; remove-gates design D1)."""

import asyncio
import io
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor
from gitrepo import Repo
from perform_shared import nothing_written
from runtesting import ADA, INIT, OK, Harness, committed, theatre
from storetesting import snapshot
from troupe.cli import main
from troupe.core.client import messages as m
from troupe.core.config import kinds
from troupe.core.errors import TroupeError
from troupe.core.runs.perform import perform

STEPS = '[{"exit": 0}]'
FIX = (
    "troupe config unset actors.tester.approvers, and write a flow whose step approves, as the "
    "audition's review flow does (troupe init --audition)."
)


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


def _events(repo: Repo) -> bytes:
    return b"".join(
        path.read_bytes()
        for path in sorted((repo.path / ".troupe" / "events").rglob("*"))
        if path.is_file()
    )


def _get(path: str) -> object:
    code, out, _ = cli("config", "get", path, "--json")
    assert code == 0
    return json.loads(out).get("value")


@contextmanager
def _before_the_rule() -> Iterator[None]:
    """Record config as troupe did before an actor's approvers were refused: no actor checks."""
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(kinds, "actor_problems", lambda *_args, **_kwargs: [])
        yield


def _refused(code: int, err: str) -> None:
    assert code == 1
    assert "config.invalid" in err or "actors.tester.approvers" in err
    assert "actors.tester.approvers: an actor has no approvers: an approval is a flow's step" in err
    assert FIX in " ".join(err.split())


# Requirement: An actor has no approvers


@pytest.mark.parametrize("value", ['["director"]', '["troupe", "director"]', "[]"])
def test_setting_an_actors_approvers_is_refused_naming_the_path_and_the_flow_fix(
    repo: Repo, value: str
) -> None:
    before = (_actor_file(repo).read_bytes(), _events(repo))
    code, _, err = cli("config", "set", f"actors.tester.approvers={value}")
    _refused(code, err)
    assert (_actor_file(repo).read_bytes(), _events(repo)) == before
    assert _get("actors.tester.approvers") is None


def test_approvers_recorded_before_the_rule_are_refused_on_the_next_change(repo: Repo) -> None:
    with _before_the_rule():
        assert cli("config", "set", 'actors.tester.approvers=["director"]')[0] == 0
    assert "approvers:" in _actor_file(repo).read_text(encoding="utf-8")
    before = _events(repo)
    code, _, err = cli("config", "set", "actors.tester.character=Careful.")
    _refused(code, err)
    assert _events(repo) == before


def test_unsetting_approvers_recorded_before_the_rule_is_recorded(repo: Repo) -> None:
    with _before_the_rule():
        assert cli("config", "set", 'actors.tester.approvers=["director"]')[0] == 0
    code, _, err = cli("config", "unset", "actors.tester.approvers")
    assert code == 0, err
    assert _get("actors.tester.approvers") is None
    assert "approvers" not in _actor_file(repo).read_text(encoding="utf-8")


def test_approvers_written_by_hand_are_refused_by_the_sweep_and_record_nothing(
    repo: Repo,
) -> None:
    path = _actor_file(repo)
    path.write_text(path.read_text(encoding="utf-8") + "approvers: [director]\n", encoding="utf-8")
    before = _events(repo)
    code, _, err = cli("config", "get", "actors.tester", "--json")
    assert code == 1
    assert "actors/tester.yaml" in err
    assert "an actor has no approvers" in err
    assert _events(repo) == before


def test_performing_an_actor_recorded_with_approvers_is_refused_recording_nothing(
    tmp_path: Path,
) -> None:
    made = Harness(committed(tmp_path))
    with _before_the_rule():
        actor(made, "writer", INIT, OK, approvers=["director"])
    before = snapshot(made.repo.path / ".troupe")
    parsed = m.PerformRequest.from_data({"actor": "writer"})
    with pytest.raises(TroupeError) as caught:
        asyncio.run(perform(parsed, made.session(), made.send, backends=made.backends()))
    assert nothing_written(made, before)
    error: Any = caught.value
    assert error.code == "config.invalid"
    assert error.details["path"] == ["actors", "writer", "approvers"]
    assert "troupe config unset actors.writer.approvers" in error.fix
