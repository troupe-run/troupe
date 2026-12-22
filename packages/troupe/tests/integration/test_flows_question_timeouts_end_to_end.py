"""A question's time limit end to end through troupe's own command line, each command its own
process: status and question show the limit, resume is refused before the deadline, and after it
resume takes the recommendation (the next step told troupe answered) or fails the step and exits 1,
the failed performance listed and its notice in the logs (spec: question-limits, "Troupe question
shows the limit", "Status shows an open question's limit", "Resume before a question's deadline is
refused", "After the deadline, resume can take the recommendation", "After the deadline, resume
can fail the step", "Logs show a question that timed out"; question-timeouts tasks 4.3).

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
from flowtesting import actor, direction_of, flow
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
OVERDUE_WITHIN = 60.0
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
        timeout=180,
        check=False,
    )


def _review(repo: Repo, timeout: str, on_timeout: str) -> tuple[Harness, str]:
    """writer, then an ask with the limit, then reviewer, performed: waiting on the question."""
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    ask = {"tool": "ask", "timeout": timeout, "onTimeout": on_timeout, "with": SHIP}
    flow(made, "review", [{"actor": "writer"}, ask, {"actor": "reviewer"}])
    performed = _troupe(repo, "perform", "review")
    assert performed.returncode == 4, performed.stderr
    return made, performed.stdout.split()[1].rstrip(":")[:8]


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


def test_before_the_deadline_status_and_question_show_it_and_resume_is_refused(
    repo: Repo,
) -> None:
    _, short = _review(repo, "1h", "recommendation")
    question = _open_question(repo)
    assert question["onTimeout"] == "recommendation"
    assert question["overdue"] is False
    line = _troupe(repo, "status").stdout.splitlines()[0]
    assert line.startswith(f'{short}  review  step ask asks director: "{HEADLINE}" (until ')
    assert line.endswith(", then takes the recommendation)")
    shown = _troupe(repo, "question", short).stdout.splitlines()
    assert any(
        line.startswith("Time limit: 1h, until ")
        and line.endswith("; then resume takes the recommendation")
        for line in shown
    )
    for argv in (("resume", short), ("resume", short, "--now", "--reason", "in a hurry")):
        refused = _troupe(repo, *argv)
        assert refused.returncode == 1, refused.stderr
        assert "until its deadline, " in refused.stderr
        assert f"troupe answer {short}" in refused.stderr
    assert _open_question(repo)["performance"].startswith(short)


def test_after_the_deadline_resume_takes_the_recommendation_and_reviewer_is_told(
    repo: Repo,
) -> None:
    made, short = _review(repo, "1s", "recommendation")
    _overdue(repo)
    line = _troupe(repo, "status").stdout.splitlines()[0]
    assert line.endswith(": resume takes the recommendation)")
    assert "(overdue since " in line
    assert any(
        line.startswith("Overdue since ") and line.endswith(": resume takes the recommendation")
        for line in _troupe(repo, "question", short).stdout.splitlines()
    )
    resumed = _troupe(repo, "resume", short, "--reason", "checking in")
    assert resumed.returncode == 0, resumed.stderr
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"
    runs = json.loads(_troupe(repo, "status", short, "--json").stdout)["runs"]
    reviewer = next(run for run in runs if run["step"] == "reviewer")
    told = direction_of(made, reviewer["runId"])
    assert "Answered yes by system:core@" in told
    assert "took the recommendation." in told
    logs = _troupe(repo, "logs", short)
    assert logs.returncode == 0, logs.stderr
    answer = next(line for line in logs.stdout.splitlines() if "answered yes by core@" in line)
    assert ", for director, the recommendation, at " in answer
    assert answer.endswith("; took the recommendation")


def test_after_the_deadline_resume_fails_the_step_exits_1_and_the_failure_is_listed(
    repo: Repo,
) -> None:
    _, short = _review(repo, "1s", "fail")
    _overdue(repo)
    rehearsed = _troupe(repo, "resume", short, "--rehearse")
    assert "would fail its step and its performance; the notice above says why." in (
        rehearsed.stdout
    ), rehearsed.stderr
    assert "No answer by " in rehearsed.stderr
    assert _open_question(repo)["performance"].startswith(short)
    resumed = _troupe(repo, "resume", short)
    assert resumed.returncode == 1, resumed.stderr
    notice_at = resumed.stderr.index("No answer by ")
    assert "its time limit fails the step, and the performance with it." in resumed.stderr
    assert f"troupe accept {short}" in resumed.stderr
    assert notice_at < resumed.stderr.index("failed; the notice above says why.")
    shown = json.loads(_troupe(repo, "status", short, "--json").stdout)
    [performance] = shown["performances"]
    assert performance["outcome"] == "failed"
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert _troupe(repo, "status").stdout.count(short) >= 1
    logs = _troupe(repo, "logs", short)
    assert "No answer by " in logs.stdout + logs.stderr, logs.stdout
    accepted = _troupe(repo, "accept", short)
    assert accepted.returncode == 0, accepted.stderr
    assert (repo.path / "src" / "a.txt").read_text(encoding="utf-8") == "written\n"
