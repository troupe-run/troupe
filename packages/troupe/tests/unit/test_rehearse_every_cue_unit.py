"""A rehearsal of a flow that uses every cue shows each step with what it would do, and records no
event, opens no question and never makes or asks a source's checker (spec: tools, "Rehearsing a
flow with every cue", "A rehearsal records, asks and calls nothing"; rehearse-every-cue design
D7). The control test performs the same flow for real, so the checker this pins is shown to be the
one a start makes."""

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from flowmaps import as_map
from resumetesting import QUESTION, Theatre, files_theatre
from runtesting import INIT, OK, script
from troupe.core import sources
from troupe.core.client import messages as m
from troupe.core.runs.perform import perform
from troupe.core.runs.queries import status
from troupe.core.sources.observe import Checker
from troupe_vcs_files import FilesAdapter

REMOTE = "https://github.com/troupe-run/troupe.git"
FAILS = {"ends": "failed"}
TIMES_OUT = {"ends": "timed-out"}
"""Where a step's failed and timeout exits go, unrouted (step-exits design D11)."""

STEPS: list[dict[str, Any]] = [
    {"id": "build", "actor": "writer"},
    {"id": "pause", "tool": "wait", "with": {"for": {"input": "delay"}}},
    {"tool": "wait-until", "with": {"until": "09:00", "zone": "Europe/London"}},
    {"tool": "ask", "timeout": "1h", "with": QUESTION},
    {
        "tool": "wait-for",
        "timeout": "2h",
        "with": {"source": "github", "pr": 12, "transition": "merged"},
    },
    {"tool": "wait", "with": {"for": {"step": "pause", "output": "for"}}},
]


class NeverMadeError(AssertionError):
    """A source's checker was made: only a step's start makes one."""


def never_made(
    config: Mapping[str, Any], env: Mapping[str, str], remote_url: Callable[[str], str | None]
) -> Checker:
    raise NeverMadeError("a source's checker was made")


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    def no_gh(host: str, env: object) -> str | None:
        raise AssertionError(f"gh was asked for {host}'s token")

    def remote_url(self: FilesAdapter, name: str) -> str | None:
        return REMOTE if name == "origin" else None

    monkeypatch.setattr(sources, "run_gh", no_gh)
    monkeypatch.setattr(FilesAdapter, "remote_url", remote_url)
    theatre = files_theatre(tmp_path, monkeypatch)
    theatre.sources = never_made
    theatre.configure(
        ["actors", "writer"],
        {
            "runner": "scripted",
            "options": script(INIT, OK),
            "workspace": "worktree",
            "effects": {"write": ["**"]},
            "expect": [],
        },
    )
    theatre.configure(["flows", "cues"], as_map(STEPS, inputs={"delay": {"type": "duration"}}))
    return theatre


def _files(root: Path) -> dict[str, bytes]:
    """Every file under ``root``, by its path: what recording an event would change."""
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def test_a_rehearsal_of_every_cue_shows_each_step_and_changes_nothing(theatre: Theatre) -> None:
    events = theatre.path / ".troupe" / "events"
    before = _files(events)
    sent = len(theatre.sent)
    request = m.PerformRequest.from_data(
        {"actor": "cues", "rehearse": True, "inputs": {"delay": "5m"}}
    )
    result = theatre.call(perform, request)
    assert isinstance(result, m.PerformResult)
    assert result.run is None
    assert result.rehearsal is not None
    assert result.rehearsal.flow == "cues"
    assert result.rehearsal.start == "build"
    steps = [step.to_data() for step in result.rehearsal.steps or []]
    assert len(steps) == 6
    assert steps[0]["actor"] == "writer"
    assert (steps[0]["step"], steps[0]["next"]) == ("build", "pause")
    assert steps[0]["exits"] == {"done": {"step": "pause"}, "failed": FAILS, "timeout": TIMES_OUT}
    assert steps[1] == {
        "tool": {"name": "wait", "inputs": {"for": {"type": "duration", "value": 300}}},
        "step": "pause",
        "next": "wait-until",
        "exits": {"done": {"step": "wait-until"}, "failed": FAILS, "timeout": TIMES_OUT},
        "visits": {"limit": 10, "source": "default"},
    }
    assert steps[2]["tool"]["inputs"]["zone"] == {"type": "zone", "value": "Europe/London"}
    ask = steps[3]
    assert ask["tool"]["inputs"]["answer"]["data"] == {"type": "yes-no"}
    assert ask["to"] == {"role": "director", "source": "default"}
    assert ask["timeout"] == {
        "timeout": 3600,
        "timeoutSource": "step",
    }
    wait_for = steps[4]
    assert wait_for["timeout"]["timeout"] == 7200
    assert wait_for["source"] == {
        "name": "github",
        "endpoint": {"value": "https://api.github.com", "source": "default"},
        "credential": {
            "env": {"value": "GITHUB_TOKEN", "source": "default"},
            "set": False,
            "login": {"value": "gh", "source": "default"},
        },
        "repository": {"value": REMOTE, "source": "remote"},
    }
    assert steps[5] == {
        "tool": {"name": "wait", "inputs": {}},
        "references": {"for": {"step": "pause", "output": "for"}},
        "step": "wait",
        "exits": {"done": {"lands": True}, "failed": FAILS, "timeout": TIMES_OUT},
        "visits": {"limit": 10, "source": "default"},
    }
    # Nothing recorded, no question open, no update about a run or a pause.
    assert _files(events) == before
    shown = theatre.call(status, m.StatusRequest(limit=5))
    assert (shown.questions, shown.cues, shown.runs, shown.performances) == ([], [], [], [])
    kinds = {type(update) for update in theatre.sent[sent:]}
    assert not kinds & {m.PerformanceStarted, m.Started, m.Paused}


def test_performing_the_same_flow_for_real_makes_the_checker_the_rehearsal_never_does(
    theatre: Theatre,
) -> None:
    """The control: with the wait-for first, a real perform reaches it at once and makes the
    checker, so the rehearsal above would have failed had it started a step."""
    theatre.flow("checked", [STEPS[4]])
    with pytest.raises(NeverMadeError):
        theatre.call(perform, m.PerformRequest.from_data({"actor": "checked"}))
