"""An ask's inputs as each surface shows them, input to outcome, against a real git theatre: an ask
of each of the nine answer types, with a recommendation, answered with it, then a scripted step
that calls Steps. ``troupe status`` on the performance, that step's brief and its Steps result each
show the answer's type and the recommendation as given, and none shows ``None`` (spec: tools, "A
tool step's inputs read as given wherever they're shown", "An ask's brief says what it asked for";
ask-inputs-text design D1-D6; #767)."""

from pathlib import Path
from typing import Any

import pytest

from flowtesting import actor, direction_of, events, flow, run_flow, runs_of, settle
from gitrepo import Repo
from runtesting import INIT, OK, Harness, committed
from troupe.cli.render import render_run
from troupe.core.client import messages as m
from troupe.core.runs.answer import answer
from troupe.core.runs.queries import status

WHY = "it's one line"
CHOICE = {"type": "choice", "options": [{"label": "ship"}, {"label": "hold"}]}
TYPES: list[tuple[dict[str, Any], object, str, str]] = [
    # (the answer's declaration, the recommendation as given, each as every surface reads it)
    ({"type": "text"}, "Ship on Friday", "text", "Ship on Friday"),
    ({"type": "number"}, 3, "number", "3"),
    ({"type": "duration"}, "10m", "duration", "10m"),
    ({"type": "date"}, "2026-12-20", "date", "2026-12-20"),
    ({"type": "time"}, "09:00", "time", "09:00"),
    ({"type": "datetime"}, "2026-12-20T09:00+11:00", "datetime", "2026-12-20T09:00+11:00"),
    ({"type": "zone"}, "Europe/London", "zone", "Europe/London"),
    ({"type": "yes-no"}, "yes", "yes-no", "yes"),
    (CHOICE, "ship", "choice: ship, hold", "ship"),
]


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return committed(tmp_path)


def _ask(declaration: dict[str, Any], recommended: object) -> dict[str, Any]:
    return {
        "tool": "ask",
        "with": {
            "headline": "Ship the writer's change?",
            "synopsis": "writer wrote CHANGES.md.",
            "answer": declaration,
            "recommendation": {"answer": recommended, "rationale": WHY},
        },
    }


def _performed(repo: Repo, declaration: dict[str, Any], recommended: object) -> tuple[Harness, str]:
    """The ask, answered with its recommendation, then reader, which calls Steps: performed."""
    made = Harness(repo)
    actor(made, "reader", INIT, {"tool": {"name": "Steps", "input": {}}}, OK)
    flow(made, "release", [_ask(declaration, recommended), {"actor": "reader"}])
    performance = run_flow(made, "release").performance_id
    asked = m.AnswerRequest.from_data({"run": performance, "recommended": True, "reason": "agreed"})
    settle(made, answer, asked)
    return made, performance


@pytest.mark.parametrize(
    ("declaration", "recommended", "answer_shown", "recommended_shown"),
    TYPES,
    ids=[str(declaration["type"]) for declaration, *_ in TYPES],
)
def test_an_asks_answer_and_recommendation_read_as_given_in_status_brief_and_steps(
    repo: Repo,
    declaration: dict[str, Any],
    recommended: object,
    answer_shown: str,
    recommended_shown: str,
) -> None:
    made, performance = _performed(repo, declaration, recommended)
    ask, reader = runs_of(made, performance)

    shown = settle(made, status, m.StatusRequest.from_data({"run": performance})).to_data()
    [run] = [run for run in shown["runs"] if run["runId"] == ask]
    [tool_line] = [line for line in render_run(run) if line.startswith("  tool: ")]
    assert f"answer {answer_shown}, " in tool_line
    assert f"recommendation {recommended_shown} ({WHY})" in tool_line
    assert "None" not in tool_line

    told = direction_of(made, reader)
    assert f"It asked for {answer_shown}, recommending {recommended_shown} ({WHY}).\n" in told
    assert "None" not in told

    [steps] = [
        state["event"]["outputSummary"]
        for topic, state in events(made, reader)
        if topic == "Run.Reported" and state["event"]["type"] == "tool_result"
    ]
    assert f"  input answer (shaped): {answer_shown}\n" in steps
    assert f"  input recommendation (shaped): {recommended_shown} ({WHY})\n" in steps
    assert "None" not in steps
