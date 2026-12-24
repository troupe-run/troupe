"""A role's step through troupe's command line in process: rehearsal names the role and its agent,
perform's line says the agent and the role, and status and logs name them on an exit the agent
chose but not on one troupe took (spec: flows, "Rehearsal names a role's step's role and agent",
"Perform names each step as it starts"; status-and-logs, "A role's step's exit names its agent and
the role"; agent-roles design D5)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import cli
from flowtesting import actor
from gitrepo import Repo
from protocol_schemas import PROTOCOL_BASE, validator_for
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from troupe.core.exit_codes import ExitCode

STATUS = validator_for(PROTOCOL_BASE + "client/status-result.schema.json")
EDITOR = {"editor": {"description": "Edits drafts"}}


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    made = committed(tmp_path)
    for name, value in {**made.env, **ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    return made


def _finish(exit_: str, reason: str) -> dict[str, Any]:
    return {"tool": {"name": "Finish", "input": {"exit": exit_, "reason": reason}}}


def _publish(repo: Repo, review: dict[str, Any] | None = None) -> None:
    """``write`` by ``writer``, then ``review`` by the role ``editor``."""
    steps = {
        "write": {"performer": "writer", "next": "review"},
        "review": {"performer": "editor", "next": {"approve": "land", "reject": "discard"}}
        | (review or {}),
    }
    flow = {"start": "write", "steps": steps}
    code, _, err = cli("config", "set", f"flows.publish={json.dumps(flow)}")
    assert code == 0, err
    repo.commit_all("config")


def _perform() -> tuple[str, str]:
    """Perform ``publish``: its short id, and standard error."""
    _, _, err = cli("perform", "publish")
    [started] = re.findall(r"performance ([0-9a-f-]{36}) \(publish", err)
    return str(started)[:8], err


def _status(short: str) -> list[str]:
    code, out, err = cli("status", short)
    assert code == ExitCode.OK, err
    return out.splitlines()


def test_rehearsing_a_roles_step_names_the_role_and_the_agent_that_holds_it(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(made, "claude-editor", INIT, OK, roles=EDITOR, holds=["editor"])
    _publish(repo)
    code, out, err = cli("perform", "publish", "--rehearse")
    assert code == ExitCode.WOULD_CHANGE, err
    lines = out.splitlines()
    at = lines.index("step review: would perform claude-editor")
    assert lines[at + 1] == "  performer: editor (held by agent claude-editor)"
    assert "performer:" not in "\n".join(
        lines[: lines.index("step write: would perform writer") + 2]
    )


def test_perform_names_a_roles_step_agent_and_role_as_it_starts(repo: Repo) -> None:
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(
        made,
        "claude-editor",
        INIT,
        _finish("approve", "reads well"),
        OK,
        roles=EDITOR,
        holds=["editor"],
    )
    _publish(repo)
    _, err = _perform()
    assert re.search(
        r"troupe: step review: run [0-9a-f-]{36} starting \(claude-editor, as editor\);", err
    )
    assert re.search(r"troupe: step write: run [0-9a-f-]{36} starting;", err)


def test_status_and_logs_name_the_agent_and_role_of_an_exit_it_chose(repo: Repo) -> None:
    # spec: status-and-logs, "An agent's role chooses an exit"
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(
        made,
        "claude-editor",
        INIT,
        _finish("approve", "reads well"),
        OK,
        roles=EDITOR,
        holds=["editor"],
    )
    _publish(repo)
    short, _ = _perform()
    said = '  exit: approve ("reads well") by claude-editor, as editor, to land'
    assert said in _status(short)
    assert "  exit: done on to review" in _status(short)
    code, out, err = cli("logs", short)
    assert code == ExitCode.OK, err
    assert said in out.splitlines()
    code, out, err = cli("status", short, "--json")
    result = json.loads(out)
    assert list(STATUS.iter_errors(result)) == []
    [review] = [run for run in result["runs"] if run["step"] == "review"]
    assert review["exit"] == {
        "exit": "approve",
        "reason": "reads well",
        "by": "claude-editor",
        "role": "editor",
        "route": {"lands": True},
    }


def test_an_exit_troupe_took_at_a_roles_step_reads_as_any_steps(repo: Repo) -> None:
    # spec: status-and-logs, "troupe takes the exit at a role's step"
    made = Harness(repo)
    actor(made, "writer", INIT, OK)
    actor(made, "claude-editor", INIT, {"hang": True}, roles=EDITOR, holds=["editor"])
    _publish(repo, {"timeout": "1s"})
    short, _ = _perform()
    assert "  exit: timeout, ending the performance timed-out" in _status(short)
