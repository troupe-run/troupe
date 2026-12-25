"""`troupe perform <flow> --rehearse` on a flow that uses every cue, through troupe's own command
line, against a stand-in for GitHub's GraphQL API on this machine: it prints every step with what
it would do, exits 3, and leaves the theatre's events and the stand-in untouched (spec: tools,
"Rehearsing a flow with every cue", "A rehearsal records, asks and calls nothing"; spec: wait-for,
"A rehearsed wait-for shows what it would ask, and asks nothing"; rehearse-every-cue design D7).
Nothing reaches GitHub."""

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from cli_runs_shared import TROUPE
from configrecording import record_change
from core_allowance import WITHIN
from flowmaps import as_map
from flowtesting import actor
from gitrepo import Repo
from graphql_stand_in import StandIn, serving
from run_workspaces_shared import write
from runtesting import ADA, ALLOW, INIT, OK, Harness, committed
from storetesting import git_service
from troupe.core.config.projection import flush
from troupe.core.config.stream import read as read_config

REMOTE = "git@127.0.0.1:troupe-run/troupe.git"
"""The theatre's origin: the stand-in's host is the source's web host."""

FLOW: dict[str, Any] = as_map(
    [
        {"id": "build", "actor": "writer"},
        {"id": "pause", "tool": "wait", "with": {"for": {"input": "delay"}}},
        {"tool": "wait-until", "with": {"until": "09:00", "zone": "Europe/London"}},
        {
            "tool": "ask",
            "timeout": "1h",
            "with": {
                "headline": "Ship it?",
                "synopsis": "The build is done.",
                "answer": {"type": "yes-no"},
            },
        },
        {
            "tool": "wait-for",
            "timeout": "2h",
            "with": {"source": "github", "pr": 12, "transition": "merged"},
        },
        {"tool": "wait", "with": {"for": {"step": "pause", "output": "for"}}},
    ],
    inputs={"delay": {"type": "duration"}},
)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


@pytest.fixture
def stand_in() -> Iterator[StandIn]:
    with serving() as served:
        yield served


def _files(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def test_rehearsing_every_cue_prints_each_step_and_changes_and_asks_nothing(
    repo: Repo, stand_in: StandIn
) -> None:
    repo.git("remote", "add", "origin", REMOTE)
    made = Harness(repo)
    actor(made, "writer", INIT, write("src/a.txt", "written\n"), OK)
    store = git_service(made.repo, env={**ADA, **made.env})
    record_change(store, [(["flows", "cues"], FLOW)])
    flush(repo.path, read_config(store).config, {})
    repo.commit_all("config")
    events = repo.path / ".troupe" / "events"
    before = _files(events)
    env = {
        **os.environ,
        **ADA,
        **ALLOW,
        "TROUPE_SOURCE_GITHUB_ENDPOINT": stand_in.endpoint,
        "GITHUB_TOKEN": "ghp_" + "t" * 36,
    }
    rehearsed = subprocess.run(
        [*TROUPE, "perform", "cues", "--input", "delay=5m", "--rehearse"],
        cwd=repo.path,
        env=env,
        capture_output=True,
        text=True,
        timeout=6 * WITHIN,
        check=False,
    )
    assert rehearsed.returncode == 3, rehearsed.stdout + rehearsed.stderr
    out = rehearsed.stdout
    later = ", failed → ends failed, timeout → ends timed-out"
    expected = [
        "would perform the flow cues, 6 steps",
        "start: build",
        "step build: would perform writer",
        f"  exits: done → pause{later}",
        "step pause: would run the tool wait (for 5m)",
        f"  exits: done → wait-until{later}",
        "step wait-until: would run the tool wait-until (until 09:00:00 Europe/London, zone "
        "Europe/London)",
        f"  exits: done → ask{later}",
        "step ask: would run the tool ask (answer yes-no, headline Ship it?, synopsis The build "
        "is done.)",
        "    to: director (default)",
        "    timeout: 1h (step), then exits timeout",
        f"  exits: done → wait-for{later}",
        "step wait-for: would run the tool wait-for (pr 12, source github, transition merged)",
        "    timeout: 2h (step), then exits timeout",
        f"    source: github at {stand_in.endpoint} (env)",
        f"    repository: {REMOTE} (origin remote)",
        "    credential: GITHUB_TOKEN (default, set), else the gh login (default, not asked in a "
        "rehearsal)",
        f"  exits: done → wait{later}",
        "step wait: would run the tool wait (for from step pause's for)",
        f"  exits: done → land{later}",
        "Rehearsal: nothing was started or recorded.",
    ]
    lines = out.splitlines()
    for line in expected:
        assert line in lines, out
    assert "ghp_" not in out + rehearsed.stderr
    assert stand_in.requests == []
    # A question is an event, so no event recorded is no question raised.
    assert _files(events) == before
