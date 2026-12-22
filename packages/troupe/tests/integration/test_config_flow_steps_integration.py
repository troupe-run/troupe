"""One step of a flow's map, set by its path on the command line and edited by hand in the flow's
file, end to end in a real git theatre: only that step changes, and a hand edit is swept as that
step's own entries (spec: flows, "A flow is a config kind of its own", "One step set by its path";
config-hand-edits; flow-steps-map tasks 2.7)."""

import asyncio
import io
import json
from pathlib import Path
from typing import Any

import pytest

from configtesting import TESTER
from flowmaps import as_map
from gitrepo import Repo, make_repo
from runtesting import ADA
from storetesting import git_service
from troupe.cli import main
from troupe.core.client.dispatch import call
from troupe.core.client.session import Session
from troupe.core.config import aggregate
from troupe.core.exit_codes import ExitCode

FLOW = as_map(
    [
        {"actor": "writer", "id": "write"},
        {"actor": "reviewer", "id": "review", "direction": "review it"},
        {"actor": "writer", "id": "fix"},
    ]
)


def cli(*argv: str) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(list(argv), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    made = make_repo(tmp_path, "theatre")
    (made.path / ".troupe").mkdir()
    for name, value in {**made.env, **ADA}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    _set(made, ["actors", "writer"], TESTER)
    _set(made, ["actors", "reviewer"], TESTER)
    _set(made, ["flows", "review"], FLOW)
    return made


def _call(repo: Repo, method: str, params: dict[str, Any]) -> Any:  # noqa: ANN401
    session = Session(theatre=repo.path, env=dict(ADA))
    return asyncio.run(call(method, params, session, lambda _: None))


def _set(repo: Repo, path: list[str], value: object) -> Any:  # noqa: ANN401
    return _call(repo, "config-set", {"operations": [{"path": path, "value": value}]})


def _flow(repo: Repo) -> dict[str, Any]:
    value = _call(repo, "config-get", {"path": ["flows", "review"]})["value"]
    assert isinstance(value, dict)
    return value


def _flow_file(repo: Repo) -> Path:
    return repo.path / ".troupe" / "flows" / "review.yaml"


def _events(repo: Repo) -> list[Any]:
    return git_service(repo).history(aggregate.STREAM)


def _entries(event: Any) -> list[dict[str, Any]]:  # noqa: ANN401
    entries = json.loads(event.state)["changes"]
    assert isinstance(entries, list)
    return entries


def test_setting_one_steps_value_by_its_path_changes_only_that_step(repo: Repo) -> None:
    # spec: flows, "One step set by its path"
    before = _flow(repo)
    text = _flow_file(repo).read_text(encoding="utf-8")
    code, _, err = cli("config", "set", "flows.review.steps.review.direction=check the tests")
    assert code == ExitCode.OK, err
    [entry] = _entries(_events(repo)[-1])
    assert entry["path"] == ["flows", "review", "steps", "review", "direction"]
    after = _flow(repo)
    assert after["steps"]["review"] == {**before["steps"]["review"], "direction": "check the tests"}
    assert {sid: step for sid, step in after["steps"].items() if sid != "review"} == {
        sid: step for sid, step in before["steps"].items() if sid != "review"
    }
    assert {key: value for key, value in after.items() if key != "steps"} == {
        key: value for key, value in before.items() if key != "steps"
    }
    edited = _flow_file(repo).read_text(encoding="utf-8")
    assert edited == text.replace("direction: review it", "direction: check the tests")


def test_a_hand_edit_to_one_step_is_swept_as_that_steps_own_entries(repo: Repo) -> None:
    before = _flow(repo)
    path = _flow_file(repo)
    text = path.read_text(encoding="utf-8")
    edited = text.replace("direction: review it", "direction: check the tests")
    assert edited != text
    path.write_text(edited, encoding="utf-8")
    recorded = len(_events(repo))
    after = _flow(repo)
    events = _events(repo)
    assert len(events) == recorded + 1
    swept = events[-1]
    lineage = swept.lineage or {}
    assert lineage["actor"] == {"kind": "unknown"}
    assert lineage["vcs"]["source"]["path"] == ".troupe/flows/review.yaml"
    [entry] = _entries(swept)
    assert entry["path"] == ["flows", "review", "steps", "review", "direction"]
    assert entry["after"] == "check the tests"
    assert after["steps"]["review"]["direction"] == "check the tests"
    assert {sid: after["steps"][sid] for sid in ("write", "fix")} == {
        sid: before["steps"][sid] for sid in ("write", "fix")
    }
    assert path.read_text(encoding="utf-8") == edited
