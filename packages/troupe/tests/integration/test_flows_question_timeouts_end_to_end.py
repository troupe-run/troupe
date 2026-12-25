"""A question's time limit end to end through troupe's own command line, each command its own
process: status and question show the limit and where the ask step's timeout exit goes, resume is
refused before the deadline, and after it the step exits timeout: unrouted, resume exits 1 and the
performance ends timed-out, its notice in the logs; routed to discard, the work is thrown away
(spec: question-limits, "Troupe question shows the limit", "Status shows an open question's
limit", "Resume before a question's deadline is refused", "After the deadline, resume can fail the
step", "Resume after a deadline can be rehearsed", "Logs show a question that timed out";
question-timeouts tasks 4.3; step-exits design D9).

The CLI reads the machine's clock, so "after the deadline" is a limit of one second, waited out
by polling status until it says the question is overdue. The fixed-clock checks are in process,
in test_flows_question_timeouts.py."""

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import TROUPE
from core_allowance import WITHIN
from flowtesting import actor, flow
from gitrepo import Repo
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed

HEADLINE = "Ship the writer's change to reviewers?"
SHIP: dict[str, Any] = {
    "headline": HEADLINE,
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
    "recommendation": {"answer": "yes", "rationale": "the tests pass"},
}
OVERDUE_WITHIN = 2 * WITHIN
"""How long to wait for a one-second limit to pass, on a slow CI machine."""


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
        timeout=6 * WITHIN,
        check=False,
    )


def _review(repo: Repo, limit: str, **exits: str) -> str:
    """writer, then an ask with the limit and ``exits`` (its timeout's route), then reviewer,
    performed: waiting on the question. The performance's short id."""
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    ask: dict[str, Any] = {"tool": "ask", "timeout": limit, "with": SHIP}
    if exits:
        ask["next"] = {"done": "reviewer", **exits}
    flow(made, "review", [{"actor": "writer"}, ask, {"actor": "reviewer"}])
    performed = _troupe(repo, "perform", "review")
    assert performed.returncode == 4, performed.stderr
    return performed.stdout.split()[1].rstrip(":")[:8]


def _open_question(repo: Repo) -> dict[str, Any]:
    shown = _troupe(repo, "status", "--json")
    assert shown.returncode == 0, shown.stderr
    [question] = json.loads(shown.stdout)["questions"]
    return dict(question)


def _overdue(repo: Repo) -> dict[str, Any]:
    """The open question once status says it's overdue."""
    deadline = time.monotonic() + OVERDUE_WITHIN
    while True:
        question = _open_question(repo)
        if question["overdue"]:
            return question
        assert time.monotonic() < deadline, f"not overdue within {OVERDUE_WITHIN}s: {question}"
        time.sleep(0.2)


def test_before_the_deadline_status_and_question_show_where_its_timeout_goes(
    repo: Repo,
) -> None:
    short = _review(repo, "1h", timeout="discard")
    question = _open_question(repo)
    assert "onTimeout" not in question
    assert question["timeoutRoute"] == {"end": "discard"}
    assert question["overdue"] is False
    line = _troupe(repo, "status").stdout.splitlines()[0]
    assert line.startswith(f'{short}  review  step ask asks director: "{HEADLINE}" (until ')
    assert line.endswith(", then exits timeout to discard)")
    shown = _troupe(repo, "question", short).stdout.splitlines()
    assert any(
        line.startswith("Time limit: 1h, until ") and "exits timeout to discard" in line
        for line in shown
    ), shown
    for argv in (("resume", short), ("resume", short, "--now", "--reason", "in a hurry")):
        refused = _troupe(repo, *argv)
        assert refused.returncode == 1, refused.stderr
        assert "until its deadline, " in refused.stderr
        assert f"troupe answer {short}" in refused.stderr
    assert _open_question(repo)["performance"].startswith(short)


def test_after_the_deadline_an_unrouted_timeout_exits_1_and_ends_the_performance_timed_out(
    repo: Repo,
) -> None:
    short = _review(repo, "1s")
    overdue = _overdue(repo)
    assert overdue["timeoutRoute"] == {"ends": "timed-out"}
    line = _troupe(repo, "status").stdout.splitlines()[0]
    assert "(overdue since " in line
    assert line.endswith(": resume exits timeout and ends timed-out)"), line
    rehearsed = _troupe(repo, "resume", short, "--rehearse")
    assert "No answer by " in rehearsed.stderr
    assert "the step exits timeout, and the performance ends timed-out" in rehearsed.stderr
    assert _open_question(repo)["performance"].startswith(short)
    resumed = _troupe(repo, "resume", short)
    assert resumed.returncode == 1, resumed.stderr
    notice_at = resumed.stderr.index("No answer by ")
    said_at = resumed.stderr.index("the step exits timeout, and the performance ends timed-out")
    assert notice_at <= said_at
    assert f"troupe accept {short}" in resumed.stderr
    shown = json.loads(_troupe(repo, "status", short, "--json").stdout)
    [performance] = shown["performances"]
    assert performance["outcome"] == "timed-out"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    logs = _troupe(repo, "logs", short)
    assert "No answer by " in logs.stdout + logs.stderr, logs.stdout
    accepted = _troupe(repo, "accept", short)
    assert accepted.returncode == 0, accepted.stderr
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"


def test_after_the_deadline_a_timeout_routed_to_discard_throws_the_work_away(
    repo: Repo,
) -> None:
    short = _review(repo, "1s", timeout="discard")
    _overdue(repo)
    rehearsed = _troupe(repo, "resume", short, "--rehearse")
    assert "the step exits timeout, which discards the performance's work" in rehearsed.stderr
    assert _open_question(repo)["performance"].startswith(short)
    resumed = _troupe(repo, "resume", short)
    # A discard end isn't a success: resume exits 1, as an answer that discards does.
    assert resumed.returncode == 1, resumed.stderr
    assert "the step exits timeout, which discards the performance's work" in resumed.stderr
    shown = json.loads(_troupe(repo, "status", short, "--json").stdout)
    [performance] = shown["performances"]
    assert performance["outcome"] == "rejected"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") != "reviewed\n"


def test_a_rehearsed_resume_of_a_timeout_routed_on_says_the_step_exits_and_where_it_goes(
    repo: Repo,
) -> None:
    """A timeout routed to a step carries the performance on, so the rehearsal doesn't say it
    would fail (#909 review)."""
    short = _review(repo, "1s", timeout="reviewer")
    _overdue(repo)
    rehearsed = _troupe(repo, "resume", short, "--rehearse")
    assert rehearsed.returncode == 3, rehearsed.stderr  # it would change something
    assert "would fail its step, which exits timeout; the notice above says why" in (
        rehearsed.stdout
    ), rehearsed.stdout
    assert "and its performance" not in rehearsed.stdout
    assert "the step exits timeout, which goes on to step reviewer" in rehearsed.stderr
    assert _open_question(repo)["performance"].startswith(short)
