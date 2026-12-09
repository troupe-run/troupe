"""#654's example end to end, through troupe's own command line, each command its own process:
writer, offered ask, asks whether to keep the v1 flag, recommending drop; perform exits 4 saying
so; status lists the question and question shows it, asked by writer; ada answers drop; writer is
carried on with the answer, checks it and finishes, and logs show the question and the answer in
order (spec: questions, "An agent can ask a question mid-step", "Answering an agent's question
carries the agent on", "An agent's question is shown as the agent's"; mid-step-ask tasks 10.1).

A command-line process reads the real clock, so here the answer comes straight away; the answer
two days later is test_flows_mid_step_ask.py's, whose clock the test moves."""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import TROUPE
from client_schemas import check
from flowtesting import actor, flow
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed

HEADLINE = "Keep the v1 flag or drop it?"
QUESTION: dict[str, Any] = {
    "headline": HEADLINE,
    "synopsis": "Nothing in the theatre reads --v1 any more.",
    "answer": {"type": "choice", "options": [{"label": "keep"}, {"label": "drop"}]},
    "recommendation": {"answer": "drop", "rationale": "nobody passes it"},
}


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _troupe(repo: Repo, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*TROUPE, *argv],
        cwd=repo.path,
        env={**os.environ, **ADA, **ALLOW, "TZ": "Australia/Sydney"},
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _asks(question: dict[str, Any], **step: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"tool": {"name": "ask", "input": json.dumps(question), **step}}


def test_writer_asks_keep_or_drop_and_ada_answers_drop(repo: Repo) -> None:
    made = Harness(repo)
    actor(
        made,
        "writer",
        INIT,
        write("src/a.txt", "before\n"),
        _asks(QUESTION, resumed={"answer": ["drop"], "reason": "nobody uses it"}),
        write("src/b.txt", "dropped v1\n"),
        OK,
        tools=["ask"],
    )
    flow(made, "release", [{"actor": "writer"}])

    performed = _troupe(repo, "perform", "release")
    assert performed.returncode == 4, performed.stderr
    assert "troupe: step 1/1 writer called ask: waiting for an answer from director" in (
        performed.stderr
    )
    performance = performed.stdout.split()[1].rstrip(":")
    short = performance[:8]
    assert HEADLINE in performed.stdout
    assert f"troupe answer {short} <value> --reason TEXT" in performed.stdout

    status = _troupe(repo, "status")
    assert status.returncode == 0, status.stderr
    assert (
        status.stdout.splitlines()[0] == f'{short}  release  step 1/1 asks director: "{HEADLINE}"'
    )
    listed = json.loads(_troupe(repo, "status", "--json").stdout)
    [open_question] = listed["questions"]
    assert open_question["actor"] == "writer"
    [waiting] = listed["performances"]
    assert {key: waiting["cue"][key] for key in ("actor", "tool", "kind", "to")} == {
        "actor": "writer",
        "tool": "ask",
        "kind": "answer",
        "to": "director",
    }

    shown = _troupe(repo, "question", short)
    assert shown.returncode == 0, shown.stderr
    lines = shown.stdout.splitlines()
    assert lines[0] == HEADLINE
    assert "For: director (default)" in lines
    assert any(line.startswith("Asked by: writer, at step 1/1 of flow release, ") for line in lines)
    assert any("drop" in line and "nobody passes it" in line for line in lines)

    answered = _troupe(repo, "answer", short, "drop", "--reason", "nobody uses it")
    assert answered.returncode == 0, answered.stderr
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "dropped v1\n"
    shown_after = json.loads(_troupe(repo, "status", short, "--json").stdout)
    [writer] = shown_after["runs"]
    assert writer["state"] != "waiting"
    assert writer["pause"]["answered"]["answer"] == {"type": "choice", "value": ["drop"]}
    assert _troupe(repo, "question", short).returncode != 0  # answered: nothing asked now

    logs = _troupe(repo, "logs", short)
    assert logs.returncode == 0, logs.stderr
    asked_at = logs.stdout.index(f'asked director: "{HEADLINE}"')
    answer_at = logs.stdout.index("answered drop by ")
    assert asked_at < answer_at
    answer_line = logs.stdout[answer_at:].splitlines()[0]
    assert answer_line.startswith("answered drop by ada@example.com, as director, at ")
    assert answer_line.endswith(": nobody uses it")

    # Spec: client-protocol, "A log with an agent's question": in order among the run's events.
    logged = json.loads(_troupe(repo, "logs", short, "--json").stdout)
    check(logged, "logs-result.schema.json")
    kinds = [
        entry["event"]["type"] if entry["kind"] == "event" else entry["kind"]
        for entry in logged["log"]
    ]
    paused = kinds.index("run-paused")
    assert kinds[paused - 2 : paused + 3] == [
        "tool_call",
        "result",  # the paused part's
        "run-paused",
        "run-answered",
        "init",  # the carried-on part's
    ]
    followed = _troupe(repo, "logs", short, "--follow")
    assert followed.returncode == 0, followed.stderr
    assert "answered drop by ada@example.com, as director, at " in followed.stdout


def test_a_malformed_call_then_a_valid_one_asks_once(repo: Repo) -> None:
    headline_only = {"headline": HEADLINE}
    made = Harness(repo)
    actor(
        made,
        "writer",
        INIT,
        _asks(headline_only, isError=True),
        _asks(QUESTION),
        OK,
        tools=["ask"],
    )
    flow(made, "release", [{"actor": "writer"}])
    performed = _troupe(repo, "perform", "release")
    assert performed.returncode == 4, performed.stderr
    short = performed.stdout.split()[1].rstrip(":")[:8]
    shown = json.loads(_troupe(repo, "status", short, "--json").stdout)
    [writer] = shown["runs"]
    assert len(writer["pauses"]) == 1 if "pauses" in writer else writer["pause"] is not None
    logs = _troupe(repo, "logs", short).stdout
    assert logs.count(f'asked director: "{HEADLINE}"') == 1
    assert "ask's call isn't valid, so nothing was asked" in logs


def test_an_answer_that_carries_writer_on_to_a_second_question_exits_4(repo: Repo) -> None:
    # Answered, writer carries on as the same run and asks again: that run waits again with no
    # Ctrl-C pressed, so answer shows the new question and exits 4, as perform would, rather than
    # saying it was cancelled (#740 review).
    second = {**QUESTION, "headline": "Drop the v1 docs too?"}
    made = Harness(repo)
    actor(
        made,
        "writer",
        INIT,
        _asks(QUESTION, callId="q1", resumed={"answer": ["drop"]}),
        _asks(second, callId="q2", resumed={"answer": ["drop"]}),
        OK,
        tools=["ask"],
    )
    flow(made, "release", [{"actor": "writer"}])
    performed = _troupe(repo, "perform", "release")
    assert performed.returncode == 4, performed.stderr
    short = performed.stdout.split()[1].rstrip(":")[:8]

    answered = _troupe(repo, "answer", short, "drop", "--reason", "nobody uses it")
    assert answered.returncode == 4, answered.stderr
    assert "cancelled" not in answered.stderr
    assert "troupe: step 1/1 writer called ask: waiting for an answer from director" in (
        answered.stderr
    )
    assert "Drop the v1 docs too?" in answered.stdout
    [writer] = json.loads(_troupe(repo, "status", short, "--json").stdout)["runs"]
    assert writer["state"] == "waiting"

    finished = _troupe(repo, "answer", short, "drop", "--reason", "the docs go with it")
    assert finished.returncode == 0, finished.stderr
