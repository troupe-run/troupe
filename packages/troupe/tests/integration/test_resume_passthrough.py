"""A run that carries on keeps the pass-through names its start recorded, reads their values from
the environment of the command that carries it on, and is checked against today's policy before
anything is recorded (spec: run-runtime, "A resumed run keeps its names"; policy, "Policy rechecked
when a run carries on"; env-passthrough design D4)."""

import dataclasses
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, events, run_flow, settle
from gitrepo import Repo
from perform_runtime_shared import _runner_commands
from runtesting import INIT, OK, Harness, committed
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.runs.resume import resume

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
WAIT = {
    "tool": {
        "name": "wait",
        "input": {"for": "15m"},
        "callId": "c7",
        "resumed": {"early": "no"},
    }
}
BEFORE, AFTER = "/work/before/.venv", "/work/after/.venv"


class _Clocked(Harness):
    """A harness whose sessions read ``now``, which the test moves on."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _paused(made: _Clocked) -> m.RunSummary:
    actor(made, "tester", INIT, WAIT, OK, tools=["wait"], env=["VIRTUAL_ENV"])
    paused = run_flow(made, "tester")
    assert paused.state == "waiting"
    made.now = NOW + timedelta(minutes=15)
    return paused


def _resume(made: Harness, run: str) -> None:
    settle(made, resume, m.ResumeRequest.from_data({"run": run}))


def _topics(made: Harness, run_id: str) -> list[str]:
    return [topic for topic, _ in events(made, run_id)]


def test_a_resumed_run_keeps_its_names_and_reads_today_s_values(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _Clocked(repo)
    made.env = {**made.env, "VIRTUAL_ENV": BEFORE, "OTHER_TOOL_HOME": "/work/other"}
    commands = _runner_commands(monkeypatch)
    paused = _paused(made)
    # The actor now lists another name, and the value has moved: the run carries on with the
    # names its start recorded and the value the carrying-on command's environment holds.
    actor(made, "tester", INIT, WAIT, OK, tools=["wait"], env=["OTHER_TOOL_HOME"])
    made.env = {**made.env, "VIRTUAL_ENV": AFTER}
    _resume(made, paused.performance_id)
    assert [dict(command.env).get("VIRTUAL_ENV") for command, _ in commands] == [BEFORE, AFTER]
    assert all("OTHER_TOOL_HOME" not in command.env for command, _ in commands)
    assert _topics(made, paused.run_id)[-2:] == ["Run.Ended", "Run.Exited"]


def test_policy_is_rechecked_when_a_run_carries_on(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _Clocked(repo)
    made.env = {**made.env, "VIRTUAL_ENV": BEFORE}
    commands = _runner_commands(monkeypatch)
    paused = _paused(made)
    before = _topics(made, paused.run_id)
    made.env = {**made.env, "TROUPE_POLICY_RUNNER_ENV_FORBIDDEN": "VIRTUAL_*"}
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.performance_id)
    assert refused.value.code == "policy.runner-env-forbidden"
    details: dict[str, Any] = refused.value.details
    assert details["name"] == "VIRTUAL_ENV"
    assert details["pattern"] == "VIRTUAL_*"
    assert BEFORE not in str(refused.value.to_data())
    # Nothing recorded and no runner started: the run still waits where it paused.
    assert _topics(made, paused.run_id) == before
    assert len(commands) == 1


def _setting_listed(made: _Clocked) -> m.RunSummary:
    """A run whose list came from TROUPE_SETTING_RUNNER_ENV, paused, with the setting since
    changed to list another name."""
    made.env = {
        **made.env,
        "VIRTUAL_ENV": BEFORE,
        "OTHER_TOOL_HOME": "/work/other",
        "TROUPE_SETTING_RUNNER_ENV": "VIRTUAL_ENV",
    }
    actor(made, "tester", INIT, WAIT, OK, tools=["wait"])
    paused = run_flow(made, "tester")
    assert paused.state == "waiting"
    made.now = NOW + timedelta(minutes=15)
    made.env = {**made.env, "TROUPE_SETTING_RUNNER_ENV": "OTHER_TOOL_HOME"}
    return paused


def test_policy_forbidding_a_recorded_name_today_s_list_drops_refuses_before_recording(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _Clocked(repo)
    commands = _runner_commands(monkeypatch)
    paused = _setting_listed(made)
    before = _topics(made, paused.run_id)
    made.env = {**made.env, "TROUPE_POLICY_RUNNER_ENV_FORBIDDEN": "VIRTUAL_ENV"}
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.performance_id)
    assert refused.value.code == "policy.runner-env-forbidden"
    assert refused.value.details["name"] == "VIRTUAL_ENV"
    assert refused.value.details["setBy"] == "TROUPE_SETTING_RUNNER_ENV"
    assert _topics(made, paused.run_id) == before  # no Run.Resumed
    assert len(commands) == 1


def test_a_name_only_today_s_list_holds_never_refuses_a_carried_run(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _Clocked(repo)
    commands = _runner_commands(monkeypatch)
    paused = _setting_listed(made)
    made.env = {**made.env, "TROUPE_POLICY_RUNNER_ENV_FORBIDDEN": "OTHER_TOOL_HOME"}
    _resume(made, paused.performance_id)
    assert [dict(command.env).get("VIRTUAL_ENV") for command, _ in commands] == [BEFORE, BEFORE]
    assert all("OTHER_TOOL_HOME" not in command.env for command, _ in commands)
    assert _topics(made, paused.run_id)[-2:] == ["Run.Ended", "Run.Exited"]
