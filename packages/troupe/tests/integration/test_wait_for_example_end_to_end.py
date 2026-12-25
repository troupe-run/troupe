"""The issue's own example end to end (#657; wait-for task 9.1): writer opens PR 12, a wait-for step
waits for it to merge, ada merges it, and troupe resume carries the flow on, the reviewer's brief
saying "PR #12 merged by ada at 10:31". Once in process, the source a fake; once through troupe's
own command line, each command its own process, against the real GitHub source and a stand-in for
GitHub's GraphQL API on this machine. Nothing reaches GitHub (spec: wait-for, "A flow step waits
for a pull request transition", "Resume checks it once, and is refused while it still waits", "The
next step's brief says what troupe saw", "What troupe sees is recorded by the source's system
actor")."""

import dataclasses
import json
import os
import subprocess
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from cli_runs_shared import TROUPE
from core_allowance import WITHIN
from flowtesting import actor, direction_of, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from graphql_stand_in import StandIn, data, event, pull_request, serving
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from sourcetesting import FakeSource
from troupe.core.client import messages as m
from troupe.core.client.session import Session
from troupe.core.errors import TroupeError
from troupe.core.runs import acting
from troupe.core.runs.resume import resume

NOW = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
SAID = "PR #12 merged by ada at 10:31"
"""What the reviewer's brief says troupe saw (the issue's example)."""
TOKEN = "ghp_" + "t" * 36
REMOTE = "git@127.0.0.1:troupe-run/troupe.git"
"""The theatre's origin: the stand-in's host is the source's web host, as github.com is for
api.github.com."""


def _release(made: Harness) -> None:
    """writer opens PR 12 and says so with Output; wait-for waits for it to merge; reviewer
    reviews."""
    opened = {"tool": {"name": "Output", "input": {"name": "pr", "value": 12}}}
    actor(
        made,
        "writer",
        INIT,
        write("src/a.txt", "written\n"),
        opened,
        OK,
        outputs={"pr": {"type": "number"}},
    )
    actor(made, "reviewer", INIT, write("src/b.txt", "reviewed\n"), OK)
    waits = {
        "tool": "wait-for",
        "with": {
            "source": "github",
            "pr": {"step": "write", "output": "pr"},
            "transition": "merged",
        },
    }
    flow(made, "release", [{"actor": "writer", "id": "write"}, waits, {"actor": "reviewer"}])


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


# In process, the source a fake


class _Sourced(Harness):
    """A harness whose sessions read ``now`` and ask ``github``."""

    now: datetime = NOW
    github: FakeSource

    def session(self) -> Session:
        return dataclasses.replace(
            super().session(), clock=lambda: self.now, zone=self._zone, sources=self.github.checkers
        )

    def _zone(self, env: Mapping[str, str]) -> ZoneInfo:
        return ZoneInfo("UTC")


def _resume(made: Harness, performance: str) -> m.ResumeResult:
    result: m.ResumeResult = settle(made, resume, m.ResumeRequest.from_data({"run": performance}))
    return result


def test_the_example_in_process(repo: Repo) -> None:
    made = _Sourced(repo)
    made.github = FakeSource(lambda: made.now)
    made.github.open(12)
    _release(made)
    paused = run_flow(made, "release")
    assert paused.state == "waiting"
    made.now += timedelta(minutes=42)
    with pytest.raises(TroupeError) as refused:
        _resume(made, paused.performance_id)
    assert refused.value.code == "performance.still-waiting"
    assert "still waiting for PR #12 to merge (open, checked 10:42 UTC)" in str(refused.value)
    made.now = datetime(2026, 12, 5, 11, 5, tzinfo=UTC)
    made.github.merge(12, by="ada", at="2026-12-05T10:31:00Z")
    _resume(made, paused.performance_id)
    _writer, waited, reviewer = runs_of(made, paused.performance_id)
    assert SAID in direction_of(made, reviewer)
    observed = [state for topic, state in events(made, waited) if topic == "Run.Observed"]
    assert [o["outcome"] for o in observed] == ["not-yet", "not-yet", "reached"]
    github = acting.source_actor("github").id
    assert {o["_lineage"]["actor"]["id"] for o in observed} == {github}
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"


# Through the command line, against the real GitHub source and a stand-in for GitHub


@pytest.fixture
def stand_in() -> Iterator[StandIn]:
    with serving() as served:
        yield served


def _troupe(repo: Repo, stand_in: StandIn, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        **ADA,
        **ALLOW,
        "TZ": "UTC",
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


def test_the_example_through_the_command_line(repo: Repo, stand_in: StandIn) -> None:
    repo.git("remote", "add", "origin", REMOTE)
    made = Harness(repo)
    _release(made)
    stand_in.answer_data(data(pull_request(), "troupe-run/troupe"))
    performed = _troupe(repo, stand_in, "perform", "release")
    assert performed.returncode == 4, performed.stderr
    assert "wait-for: waiting for PR #12 to merge (open, checked " in performed.stderr
    short = performed.stdout.split()[1].rstrip(":")[:8]
    status = _troupe(repo, stand_in, "status")
    asked = len(stand_in.requests)
    assert "step wait-for: waiting for PR #12 to merge (open, checked " in status.stdout
    assert len(stand_in.requests) == asked  # status doesn't ask GitHub
    refused = _troupe(repo, stand_in, "resume", short)
    assert refused.returncode == 1, refused.stderr
    assert "still waiting for PR #12 to merge (open, checked " in refused.stderr
    merged = pull_request(
        state="MERGED",
        merged=True,
        mergedAt="2026-12-05T10:31:00Z",
        mergedBy={"login": "ada"},
        closeEvents=event("2026-12-05T10:31:00Z"),
    )
    stand_in.answer_data(data(merged, "troupe-run/troupe"))
    resumed = _troupe(repo, stand_in, "resume", short)
    assert resumed.returncode == 0, resumed.stderr
    assert (repo.path / "src" / "b.txt").read_text(encoding="utf-8") == "reviewed\n"
    runs = json.loads(_troupe(repo, stand_in, "status", short, "--json").stdout)["runs"]
    reviewer = next(run for run in runs if run["step"] == "reviewer")
    assert SAID in direction_of(made, reviewer["runId"])
    logs = _troupe(repo, stand_in, "logs", short)
    assert logs.returncode == 0, logs.stderr
    github = acting.source_actor("github").id
    seen = [line for line in logs.stdout.splitlines() if f"{github} saw PR #12" in line]
    assert len(seen) == 3, logs.stdout
    assert seen[-1].endswith(
        f"{github} saw PR #12 in troupe-run/troupe merged by ada at 2026-12-05T10:31:00Z"
    )
    assert all(r.headers["Authorization"] == f"bearer {TOKEN}" for r in stand_in.requests)
