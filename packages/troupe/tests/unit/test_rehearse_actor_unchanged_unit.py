"""An actor's rehearsal, and an actor-only flow's, are what they were before tool steps showed what
they'd resolve (spec: tools, "An actor's rehearsal shows only its run"; rehearse-every-cue design
D4). A differential test: the data and the CLI's lines in rehearse_actor_golden.json were captured
from main's code (troupe 3eee4aaa) before rehearse-every-cue changed anything, since main's code
can't be imported beside this branch's. A deliberate change to an actor's rehearsal updates them in
the same commit: flow-steps-map (design D5) named the flow's steps by id, with each one's ``next``,
its exits and the flow's ``start``, and took approvers off steps; the actors' own are unchanged.
step-exits (design D11) records an unrouted timeout as ending ``timed-out``, writes no ``next``,
and shows a route to the landing as ``land``."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from resumetesting import Theatre, files_theatre
from runtesting import INIT, OK, script
from troupe.cli.commands import _render_rehearsal
from troupe.core.client import messages as m
from troupe.core.config.stream import read as read_config
from troupe.core.runs.perform import perform

CONFIG = "<config>"
"""The config version, which holds event ids, in place of its hash."""


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    theatre = files_theatre(tmp_path, monkeypatch)
    theatre.configure(
        ["actors", "writer"],
        {
            "runner": "scripted",
            "options": script(INIT, OK),
            "workspace": "worktree",
            "effects": {"write": ["**"]},
            "expect": ["notes.md"],
            "character": "You write.",
            "approvers": ["director"],
        },
    )
    theatre.configure(
        ["actors", "tidier"],
        {
            "runner": "scripted",
            "options": script(INIT, OK),
            "workspace": "theatre",
            "effects": {"write": ["notes.md"], "delete": ["old.md"]},
            "expect": [],
        },
    )
    theatre.configure(
        ["actors", "checker"],
        {
            "runner": "scripted",
            "options": script(INIT, OK),
            "workspace": "worktree",
            "effects": {"write": ["checked.md"]},
            "expect": [],
            "approvers": ["director"],
        },
    )
    theatre.flow(
        "pair",
        [
            {"id": "first", "actor": "writer", "direction": "Write the notes."},
            {"actor": "checker"},
        ],
    )
    return theatre


def _rehearsed(theatre: Theatre, name: str, direction: str | None = None) -> dict[str, Any]:
    asked = {"actor": name, "rehearse": True, **({"direction": direction} if direction else {})}
    result = theatre.call(perform, m.PerformRequest.from_data(asked))
    assert isinstance(result, m.PerformResult)
    assert result.rehearsal is not None
    data = result.rehearsal.to_data()
    heads = read_config(theatre.store()).heads
    text = json.dumps(data)
    for head in heads:
        text = text.replace(head, CONFIG)
    replaced: dict[str, Any] = json.loads(text)
    return replaced


def _lines(data: dict[str, Any]) -> list[str]:
    shown = io.StringIO()
    _render_rehearsal(data, shown)
    return shown.getvalue().splitlines()


GOLDEN: dict[str, Any] = json.loads(
    (Path(__file__).parent / "rehearse_actor_golden.json").read_text(encoding="utf-8")
)
"""Each case's data and lines, captured from main's code."""


@pytest.mark.parametrize(
    ("name", "direction"),
    [("writer", "Fix it."), ("tidier", None), ("pair", "Do the pair.")],
)
def test_an_actors_rehearsal_and_an_actor_only_flows_are_as_on_main(
    theatre: Theatre, name: str, direction: str | None
) -> None:
    data = _rehearsed(theatre, name, direction)
    assert {"data": data, "lines": _lines(data)} == GOLDEN[name]
