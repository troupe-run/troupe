"""#653's own example end to end, with the scripted runner and a clock the test moves on: tester,
offered wait, starts a build, calls wait for 15 minutes halfway through, and is carried on as the
same run once the wait is due (runner-resume task 10.1; spec: pauses, "Perform exits 4 at a pause",
"Resume carries an agent's run on as the same run").

perform's exit 4 on the command line is in test_mid_step_pause.py, and resume's refusal before the
wait is due in test_mid_step_resume.py, both on the real clock; this test moves the clock past the
wait, which the command line can't."""

import dataclasses
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, events, flow, run_flow, settle
from gitrepo import Repo
from run_workspaces_shared import write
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
        # The scripted runner ends its run with an error unless the call's result holds this:
        # the wait's output, carried to the agent, says it ran its whole time.
        "resumed": {"early": "no"},
    }
}


class _Clocked(Harness):
    """A harness whose sessions read ``now``, which the test moves on."""

    now: datetime = NOW

    def session(self) -> Session:
        return dataclasses.replace(super().session(), clock=lambda: self.now)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _resume(made: Harness, run: str) -> m.ResumeResult:
    result: m.ResumeResult = settle(made, resume, m.ResumeRequest.from_data({"run": run}))
    return result


def _topics(made: Harness, stream: str) -> list[str]:
    return [topic for topic, _ in events(made, stream)]


def test_tester_waits_15_minutes_mid_step_and_carries_on_as_the_same_run(repo: Repo) -> None:
    made = _Clocked(repo)
    steps: list[dict[str, Any]] = [
        INIT,
        write("build.log", "build started\n"),
        WAIT,
        write("report.md", "the build passed\n"),
        OK,
    ]
    actor(made, "tester", *steps, tools=["wait"])

    # perform stops at the wait: the run waits, which is perform's exit 4.
    paused = run_flow(made, "tester")
    assert paused.state == "waiting"
    assert _topics(made, paused.run_id)[-1] == "Run.Paused"

    # Five minutes in, resume is refused, naming the time it's due and --now.
    made.now = NOW + timedelta(minutes=5)
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.performance_id)
    assert refused.value.code == "performance.not-due"
    assert "hasn't come yet" in refused.value.problem
    assert f"troupe resume {paused.performance_id[:8]} --now --reason" in refused.value.fix
    assert datetime.fromisoformat(refused.value.details["until"]) == NOW + timedelta(minutes=15)
    assert _topics(made, paused.run_id)[-1] == "Run.Paused"

    # Once it's due, the same run carries on with the wait's output and finishes.
    made.now = NOW + timedelta(minutes=15)
    _resume(made, paused.performance_id)
    history = events(made, paused.run_id)
    topics = [topic for topic, _ in history]
    marks = ("Run.Started", "Run.Paused", "Run.Resumed", "Run.Ended")
    assert [t for t in topics if t in marks] == list(marks)
    [(_, resumed)] = [(t, s) for t, s in history if t == "Run.Resumed"]
    assert resumed["early"] is False
    [(_, ended)] = [(t, s) for t, s in history if t == "Run.Ended"]
    assert ended["outcome"]["outcome"] == "succeeded"
    assert ended["changes"]["added"] == 2  # build.log before the wait, report.md after it


@pytest.mark.parametrize("own", [True, False], ids=["it-writes", "it-writes-nothing"])
def test_a_paused_step_between_two_others_carries_the_work_before_it_on(
    repo: Repo, own: bool
) -> None:
    """The paused actor is step 2 of 3: re-entered, it's built on step 1's work, and step 3 is
    built on both, whether step 2 wrote anything itself or not (review of 4d7cbb0d)."""
    made = _Clocked(repo)
    actor(made, "writer", INIT, write("work/a.txt", "written\n"), OK)
    mine = [write("work/b.txt", "tested\n")] if own else []
    actor(made, "tester", INIT, WAIT, *mine, OK, tools=["wait"])
    actor(made, "reviewer", INIT, write("work/c.txt", "reviewed\n"), OK)
    flow(made, "review", [{"actor": "writer"}, {"actor": "tester"}, {"actor": "reviewer"}])

    paused = run_flow(made, "review")
    assert paused.state == "waiting"
    made.now = NOW + timedelta(minutes=15)
    _resume(made, paused.performance_id)

    landed = {
        name: (repo.path / "work" / name).read_text(encoding="utf-8")
        for name in ("a.txt", "b.txt", "c.txt")
        if (repo.path / "work" / name).exists()
    }
    expected = {"a.txt": "written\n", "c.txt": "reviewed\n"}
    assert landed == ({**expected, "b.txt": "tested\n"} if own else expected)
