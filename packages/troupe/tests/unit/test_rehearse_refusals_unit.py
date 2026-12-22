"""What a rehearsal refuses before any step would start, it refuses with the code a real perform
does, and neither records anything (spec: tools, "A rehearsal refuses what perform refuses, with
the same code"; rehearse-every-cue design, Context). Each flow is written by hand, as a person
would, so the sweep that every perform runs first meets it, rehearsed or not."""

from pathlib import Path
from typing import Any

import pytest

from resumetesting import Theatre, files_theatre
from troupe.core.client import messages as m
from troupe.core.errors import TroupeError
from troupe.core.runs.perform import perform

WAIT = {"id": "pause", "tool": "wait", "with": {"for": "1m"}}


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    return files_theatre(tmp_path, monkeypatch)


def _events(theatre: Theatre) -> dict[str, bytes]:
    """Every file under .troupe/events, by its path: what a recorded event would change."""
    root = theatre.path / ".troupe" / "events"
    if not root.exists():
        return {}
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def _refusal(theatre: Theatre, asked: dict[str, Any]) -> TroupeError:
    before = _events(theatre)
    error = theatre.refused(perform, m.PerformRequest.from_data(asked))
    assert _events(theatre) == before
    return error


def _both(theatre: Theatre, asked: dict[str, Any]) -> tuple[TroupeError, TroupeError]:
    """The refusal of ``asked`` rehearsed, then for real."""
    rehearsed = _refusal(theatre, {**asked, "rehearse": True})
    real = _refusal(theatre, asked)
    return rehearsed, real


def _hand_written(theatre: Theatre, name: str, text: str) -> None:
    """A flow's file as a person wrote it, which config hasn't seen."""
    flows = theatre.path / ".troupe" / "flows"
    flows.mkdir(parents=True, exist_ok=True)
    (flows / f"{name}.yaml").write_text(text, encoding="utf-8")


HAND_WRITTEN = {
    "an output its step doesn't have": (
        "start: pause\n"
        "steps:\n"
        "  pause:\n    tool: wait\n    next: settle\n    with:\n      for: 1m\n"
        "  settle:\n    tool: wait\n    with:\n      for: {step: pause, output: nope}\n"
    ),
    "an input its tool refuses": (
        "steps:\n  wait:\n    tool: wait\n    with:\n      for: ten minutes\n"
    ),
    "a source troupe doesn't know": (
        "steps:\n  merged:\n    tool: wait-for\n    with:\n      source: gitlab\n      pr: 12\n"
        "      transition: merged\n"
    ),
}


SAYS = {
    "an output its step doesn't have": "step settle (wait)'s with.for: wait has no output nope",
    "an input its tool refuses": "step wait's with.for isn't a duration",
    "a source troupe doesn't know": (
        "step merged (wait-for)'s with.source isn't a source troupe knows"
    ),
}
"""What each refusal names, so each is refused for its own fault."""


@pytest.mark.parametrize("case", sorted(HAND_WRITTEN))
def test_a_hand_written_flow_is_refused_by_perform_and_its_rehearsal_alike(
    theatre: Theatre, case: str
) -> None:
    _hand_written(theatre, "shaky", HAND_WRITTEN[case])
    rehearsed, real = _both(theatre, {"actor": "shaky"})
    assert rehearsed.code == real.code
    assert rehearsed.details == real.details
    assert real.code == "config.file-invalid"
    assert SAYS[case] in real.problem


def test_a_missing_input_is_refused_by_perform_and_its_rehearsal_alike(theatre: Theatre) -> None:
    theatre.configure(
        ["flows", "pr-wait"],
        {
            "inputs": {"pr": {"type": "number"}},
            "steps": {
                "merged": {
                    "tool": "wait-for",
                    "with": {"source": "github", "pr": {"input": "pr"}, "transition": "merged"},
                }
            },
        },
    )
    rehearsed, real = _both(theatre, {"actor": "pr-wait"})
    assert rehearsed.code == real.code == "performance.input-refused"
    assert rehearsed.details == real.details


def test_an_input_out_of_its_tool_inputs_bounds_is_refused_alike(theatre: Theatre) -> None:
    theatre.configure(
        ["flows", "pr-wait"],
        {
            "inputs": {"pr": {"type": "number"}},
            "steps": {
                "merged": {
                    "tool": "wait-for",
                    "with": {"source": "github", "pr": {"input": "pr"}, "transition": "merged"},
                }
            },
        },
    )
    rehearsed, real = _both(theatre, {"actor": "pr-wait", "inputs": {"pr": "0"}})
    assert rehearsed.code == real.code == "performance.input-refused"
    assert rehearsed.details == real.details
    assert "step merged (wait-for)'s with.pr" in rehearsed.problem


def test_a_flow_with_a_wait_step_isnt_refused_for_it(theatre: Theatre) -> None:
    """The cases above are refused for what they hold, not for being flows of tool steps."""
    theatre.flow("calm", [WAIT])
    result = theatre.call(perform, m.PerformRequest.from_data({"actor": "calm", "rehearse": True}))
    assert isinstance(result, m.PerformResult)
    assert result.rehearsal is not None
