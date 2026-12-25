"""A rehearsed resume of a wait-for past its deadline, through troupe's own command line, against
the real GitHub source and a stand-in for GitHub's GraphQL API on this machine: it says the step
would fail and exit timeout, its notice saying where that goes (unrouted, the performance ends
timed-out), and changes nothing (spec: wait-for, "A wait-for can have a time limit that fails its
step"; question-limits, "Resume after a deadline can be rehearsed"; step-exits design D9). Nothing
reaches GitHub."""

import os
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from cli_runs_shared import TROUPE
from core_allowance import WITHIN
from flowtesting import actor, flow
from gitrepo import Repo
from graphql_stand_in import StandIn, data, pull_request, serving
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed

TOKEN = "ghp_" + "t" * 36
REMOTE = "git@127.0.0.1:troupe-run/troupe.git"
"""The theatre's origin: the stand-in's host is the source's web host."""


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


@pytest.fixture
def stand_in() -> Iterator[StandIn]:
    with serving() as served:
        yield served


def _troupe(repo: Repo, stand_in: StandIn, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        **ADA,
        **ALLOW,
        "TROUPE_SOURCE_GITHUB_ENDPOINT": stand_in.endpoint,
        "GITHUB_TOKEN": TOKEN,
    }
    return subprocess.run(
        [*TROUPE, *argv],
        cwd=repo.path,
        env=env,
        capture_output=True,
        text=True,
        timeout=6 * WITHIN,
        check=False,
    )


def test_a_rehearsed_resume_past_the_deadline_says_the_step_would_exit_timeout(
    repo: Repo, stand_in: StandIn
) -> None:
    """The CLI reads the machine's clock, so the deadline is a one-second limit, waited out."""
    repo.git("remote", "add", "origin", REMOTE)
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    waits = {
        "tool": "wait-for",
        "timeout": "1s",
        "with": {"source": "github", "pr": 12, "transition": "merged"},
    }
    flow(made, "release", [{"actor": "writer"}, waits, {"actor": "reviewer"}])
    stand_in.answer_data(data(pull_request(), "troupe-run/troupe"))
    performed = _troupe(repo, stand_in, "perform", "release")
    assert performed.returncode == 4, performed.stderr
    short = performed.stdout.split()[1].rstrip(":")[:8]
    time.sleep(2.1)
    rehearsed = _troupe(repo, stand_in, "resume", short, "--rehearse")
    said = "would fail its step, which exits timeout; the notice above says why, and where"
    assert said in rehearsed.stdout, rehearsed.stdout + rehearsed.stderr
    assert "the step exits timeout, and the performance ends timed-out" in rehearsed.stderr
    assert "and its performance" not in rehearsed.stdout
    assert "would carry its performance on" not in rehearsed.stdout
    assert "waiting" in _troupe(repo, stand_in, "status", short).stdout
