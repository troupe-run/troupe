"""Perform reaching an ask, through the CLI against a stand-in core (spec: questions, "Asking
pauses the performance on its question"; questions design D13)."""

from pathlib import Path
from typing import Any

import pytest

from cli_core_stand_in import StandIn, stand_in
from troupe.cli.render import cue_said
from troupe.core.client.messages import Paused, PerformResult, Started
from troupe.core.exit_codes import ExitCode

RUN_ID = "5e1c2a3b-0000-4000-8000-00000000000a"
PERFORMANCE = "7a1c0d2e-0000-4000-8000-00000000000a"
SHORT = PERFORMANCE[:8]
AT = "2026-12-05T03:22:00.000Z"
HEADLINE = "Ship the writer's change to reviewers?"
QUESTION = {
    "headline": HEADLINE,
    "synopsis": "writer changed the CLI's flags.",
    "answer": {"type": "yes-no"},
    "to": "director",
    "toSource": "default",
}
CUE = {"kind": "answer", "question": QUESTION}
SHAPE = "https://troupe.run/protocol/question.schema.json#/$defs/headline"


@pytest.fixture
def core(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> StandIn:
    return stand_in(monkeypatch, tmp_path)


def _paused() -> PerformResult:
    run: dict[str, Any] = {
        "runId": RUN_ID,
        "performanceId": PERFORMANCE,
        "step": "confirm",
        "seq": 1,
        "state": "waiting",
        "startedBy": {"kind": "human", "id": "ada@example.com", "source": "env"},
        "startedAt": AT,
        "events": 0,
        "tool": {"name": "ask", "inputs": {"headline": {"shape": SHAPE, "data": HEADLINE}}},
        "pause": {"cue": CUE, "pausedAt": AT},
    }
    performance = {
        "performanceId": PERFORMANCE,
        "performed": {"kind": "flow", "name": "review"},
        "steps": 2,
        "state": "waiting",
        "step": "confirm",
        "seq": 1,
        "runs": [RUN_ID],
        "cue": {
            "step": "confirm",
            "seq": 1,
            "tool": "ask",
            "kind": "answer",
            "to": "director",
            "headline": HEADLINE,
        },
    }
    return PerformResult.from_data({"run": run, "performance": performance})


def test_perform_reaching_an_ask_names_question_and_answer_and_exits_4(core: StandIn) -> None:
    started = Started.from_data(
        {
            "kind": "started",
            "runId": RUN_ID,
            "performanceId": PERFORMANCE,
            "step": "confirm",
            "seq": 1,
            "visit": 1,
            "steps": 2,
            "tool": "ask",
        }
    )
    paused = Paused.from_data(
        {
            "kind": "paused",
            "runId": RUN_ID,
            "performanceId": PERFORMANCE,
            "step": "confirm",
            "seq": 1,
            "steps": 2,
            "tool": "ask",
            "cue": CUE,
        }
    )
    core.reply("perform", _paused(), started, paused)
    ran = core.run("perform", "review")
    assert ran.code == ExitCode.WAITING
    assert "troupe: step confirm (ask): waiting for an answer from director." in ran.err
    assert (
        ran.out[0]
        == f"performance {PERFORMANCE}: step confirm (ask): waiting for an answer from director"
    )
    assert f"  {HEADLINE}" in ran.out
    assert any(line.endswith(f"troupe question {SHORT}") for line in ran.out)
    assert any(f"troupe answer {SHORT} <value> --reason TEXT" in line for line in ran.out)
    assert f"`troupe discard {SHORT}`" in ran.stderr


def test_a_question_cue_is_said_naming_its_role() -> None:
    assert cue_said(CUE) == "waiting for an answer from director"
    assert cue_said({"kind": "answer", "to": "director"}) == "waiting for an answer from director"


def _failed() -> PerformResult:
    """An ask whose recommendation no longer fits: its run ends failed with no error, since a tool's
    run carries none, and its notice says why (questions design D5)."""
    run: dict[str, Any] = {
        "runId": RUN_ID,
        "performanceId": PERFORMANCE,
        "step": "confirm",
        "seq": 2,
        "state": "ended",
        "outcome": "failed",
        "startedBy": {"kind": "human", "id": "ada@example.com", "source": "env"},
        "startedAt": AT,
        "endedAt": AT,
        "events": 0,
        "tool": {"name": "ask", "inputs": {"headline": {"shape": SHAPE, "data": HEADLINE}}},
    }
    performance = {
        "performanceId": PERFORMANCE,
        "performed": {"kind": "flow", "name": "review"},
        "steps": 2,
        "state": "ended",
        "outcome": "failed",
        "step": "confirm",
        "seq": 2,
        "runs": [RUN_ID],
    }
    return PerformResult.from_data({"run": run, "performance": performance})


def test_an_ask_that_failed_exits_1_naming_the_step_not_crashing(core: StandIn) -> None:
    core.reply("perform", _failed())
    ran = core.run("perform", "review")
    assert ran.code == ExitCode.FAILURE
    assert (
        f"troupe: step confirm (ask) failed: performance {PERFORMANCE} failed; the notice above "
        "says why." in ran.err
    )
    assert "Traceback" not in ran.stderr
