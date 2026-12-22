"""A flow's waiting and asking lines by step id, through troupe's command line in process on a
pinned clock: perform's line on standard error and status's line for the performance, for a wait
and a wait-until tool step, a step whose actor calls wait or ask mid-step, and an ask step (spec:
pauses, "Perform exits 4 at a pause", "Status shows what a waiting performance waits for";
questions, "A performance waiting on a question says so"; agent-questions, "An agent's question is
shown as a flow's is, naming the agent"; flow-steps-map tasks 9.1, Q9)."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import cli, pin_clock
from flowtesting import actor, flow
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from troupe.core.exit_codes import ExitCode

NOW = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)
"""When perform and status run: far from midnight, so a wait's 10 or 15 minutes end the same day
and its line shows the time of day alone (troupe#742)."""
ASK: dict[str, Any] = {
    "headline": "Ship the writer's change?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
}
AGENT_ASKS: dict[str, Any] = {
    "headline": "Keep the v1 flag or drop it?",
    "synopsis": "Nothing in the theatre reads --v1 any more.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {"answer": "drop", "rationale": "unused since 0.3"},
}


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    made = committed(tmp_path)
    for name, value in {**made.env, **ADA, **ALLOW}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(made.path)
    pin_clock(monkeypatch, NOW)
    return made


def _perform(name: str) -> tuple[str, str]:
    """Perform the flow ``name``, which stops waiting: its performance's short id and standard
    error's line about what it waits for."""
    code, out, err = cli("perform", name)
    assert code == ExitCode.WAITING, err
    short = out.split()[1].rstrip(":")[:8]
    [line] = [line for line in err.splitlines() if "waiting " in line]
    return short, line


def _status_line(short: str) -> str:
    """Status's line for the performance ``short``: not its open question's, which comes first."""
    code, out, err = cli("status")
    assert code == ExitCode.OK, err
    [line] = [
        line
        for line in out.splitlines()
        if line.startswith(short) and "  step " in line and " asks " not in line
    ]
    return line


def _wait_mid_step(given: dict[str, str]) -> dict[str, Any]:
    return {"tool": {"name": "wait", "input": given, "callId": "c7"}}


def _ask_mid_step() -> dict[str, Any]:
    return {"tool": {"name": "ask", "input": json.dumps(AGENT_ASKS), "callId": "c8"}}


def _then_review(made: Harness, name: str) -> None:
    """The flow ``name``: writer's step ``write``, then reviewer's ``review``. A flow of more than
    one step, so a mid-step call is named by its step (a one-step flow's is named as one actor's,
    the steps it shows being one)."""
    actor(made, "reviewer", INIT, OK)
    flow(made, name, [{"actor": "writer", "id": "write"}, {"actor": "reviewer", "id": "review"}])


def test_a_wait_step_is_shown_by_its_id_and_tool(repo: Repo) -> None:
    # spec: pauses, "Performing a flow that waits", "A wait shown before it's due"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, OK)
    flow(
        made,
        "review",
        [
            {"actor": "writer", "id": "write"},
            {"tool": "wait", "id": "pause", "with": {"for": "10m"}},
            {"actor": "reviewer", "id": "review"},
        ],
    )
    short, line = _perform("review")
    assert line == "troupe: step pause (wait): waiting until 06:10."
    assert _status_line(short).endswith("review  step pause (wait): waiting until 06:10")


def test_a_wait_until_step_on_another_day_is_shown_with_its_date(repo: Repo) -> None:
    # spec: pauses, "A wait-until shown before tomorrow's time"
    made = Harness(repo)
    until = {"tool": "wait-until", "id": "monday", "with": {"until": "2026-12-14T09:00+00:00"}}
    flow(made, "later", [until])
    short, line = _perform("later")
    assert line == "troupe: step monday (wait-until): waiting until 2026-12-14 09:00."
    assert _status_line(short).endswith(
        "later  step monday (wait-until): waiting until 2026-12-14 09:00"
    )


def test_a_steps_actor_that_waits_mid_step_is_shown_by_the_step_and_the_actor(repo: Repo) -> None:
    # spec: pauses, "A flow's step that waits mid-step", "A mid-step wait shown"
    made = Harness(repo)
    actor(made, "writer", INIT, _wait_mid_step({"for": "15m"}), OK, tools=["wait"])
    _then_review(made, "release")
    short, line = _perform("release")
    assert line == "troupe: step write: writer called wait: waiting until 06:15."
    assert _status_line(short).endswith(
        "release  step write: writer called wait: waiting until 06:15"
    )


def test_an_ask_step_is_shown_by_its_id_and_the_role_it_asks(repo: Repo) -> None:
    # spec: questions, "A waiting performance's line"
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    flow(
        made,
        "review",
        [{"actor": "writer", "id": "write"}, {"tool": "ask", "id": "confirm", "with": ASK}],
    )
    short, line = _perform("review")
    assert line == "troupe: step confirm (ask): waiting for an answer from director."
    assert _status_line(short).endswith(
        "review  step confirm (ask): waiting for an answer from director"
    )


def test_a_steps_actor_that_asks_mid_step_is_shown_by_the_step_and_the_actor(repo: Repo) -> None:
    # spec: agent-questions, "Perform's line"
    made = Harness(repo)
    actor(made, "writer", INIT, _ask_mid_step(), OK, tools=["ask"])
    _then_review(made, "release")
    short, line = _perform("release")
    assert line == "troupe: step write: writer called ask: waiting for an answer from director."
    assert _status_line(short).endswith(
        "release  step write: writer called ask: waiting for an answer from director"
    )
