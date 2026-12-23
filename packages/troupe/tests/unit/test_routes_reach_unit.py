"""Where a step's exit takes its work, ``Routes.reach``: an exit goes on only when every route on
to ``land`` passes an actor step that builds on the work (remove-gates design D2; #899's report
against remove-gates)."""

from typing import Any

import pytest

from troupe.core.runs.routes import Routes
from troupe.core.settings import read_step_visits


def _routes(steps: dict[str, dict[str, Any]], start: str = "write") -> Routes:
    return Routes.of_flow({"start": start, "steps": steps}, start, read_step_visits({}))


# write → review → confirm (yes: land, no: fix) → fix, the flow #899 reported.
BRANCHED: dict[str, dict[str, Any]] = {
    "write": {"performer": "writer", "next": "review"},
    "review": {"performer": "reviewer", "next": "confirm"},
    "confirm": {"tool": "ask", "with": {}, "next": {"yes": "land", "no": "fix"}},
    "fix": {"performer": "fixer"},
}


def test_an_exit_keeps_the_work_when_one_route_lands_through_tool_steps_alone() -> None:
    routes = _routes(BRANCHED)
    # review's done reaches fix, an actor, but confirm's yes lands with no actor between.
    assert routes.reach("review", "done") == "keeps"
    # write's done goes to review, an actor, which builds on it on every route.
    assert routes.reach("write", "done") == "goes-on"
    assert routes.reach("fix", "done") == "lands"


@pytest.mark.parametrize(
    ("steps", "read"),
    [
        # A linear flow of actors: each step but the last goes on.
        (
            {
                "write": {"performer": "writer", "next": "review"},
                "review": {"performer": "reviewer"},
            },
            "goes-on",
        ),
        # An ask whose every answer reaches an actor before landing: the work goes on.
        (
            {
                "write": {"performer": "writer", "next": "confirm"},
                "confirm": {"tool": "ask", "with": {}, "next": {"yes": "fix", "no": "fix"}},
                "fix": {"performer": "fixer"},
            },
            "goes-on",
        ),
        # Tool steps alone after it, landing: the work is kept for that landing.
        (
            {
                "write": {"performer": "writer", "next": "settle"},
                "settle": {"tool": "wait", "with": {"for": "0s"}},
            },
            "keeps",
        ),
        # Tool steps alone that never land, and no actor: it keeps, as before.
        (
            {
                "write": {"performer": "writer", "next": "settle"},
                "settle": {"tool": "wait", "with": {"for": "0s"}, "next": "stop"},
            },
            "keeps",
        ),
    ],
    ids=["linear", "every-answer-reaches-an-actor", "tools-then-land", "tools-then-stop"],
)
def test_where_writes_done_exit_takes_its_work(steps: dict[str, dict[str, Any]], read: str) -> None:
    assert _routes(steps).reach("write", "done") == read


def test_a_loop_of_tool_steps_that_never_lands_is_walked_once() -> None:
    routes = _routes(
        {
            "write": {"performer": "writer", "next": "a"},
            "a": {"tool": "wait", "with": {}, "next": {"done": "b", "again": "fix"}},
            "b": {"tool": "wait", "with": {}, "next": "a"},
            "fix": {"performer": "fixer"},
        }
    )
    assert routes.lands_past_tools("a") is False
    assert routes.reach("write", "done") == "goes-on"
