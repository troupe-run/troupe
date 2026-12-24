"""A step's ``visits``, the visit limit it tightens the setting to, checked when the flow is set
(spec: step-visits, "Every step has a visit limit"; step-loops design D1)."""

from typing import Any

import pytest

from troupe.core.config.kinds import problems

WRITER: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
    "workspace": "worktree",
}
VISITS = ("flows", "post", "steps", "write", "visits")


def _problems(step: dict[str, Any]) -> list[tuple[Any, ...]]:
    config = {"actors": {"writer": WRITER}, "flows": {"post": {"steps": {"write": step}}}}
    return [(p.path, p.rule) for p in problems(config)]


@pytest.mark.parametrize(
    "step",
    [
        {"performer": "writer", "visits": 1},
        {"performer": "writer", "visits": 25},
        {"tool": "wait", "with": {"for": "0s"}, "visits": 3},
        {
            "tool": "ask",
            "visits": 2,
            "with": {"headline": "Go on?", "synopsis": "It ran.", "answer": {"type": "yes-no"}},
        },
    ],
    ids=["actor-1", "actor-25", "wait", "ask"],
)
def test_a_whole_number_from_1_is_accepted_on_every_kind_of_step(step: dict[str, Any]) -> None:
    assert _problems(step) == []


@pytest.mark.parametrize(
    ("visits", "rule"),
    [
        (0, "it must be at least 1 (the flow schema)"),
        (-1, "it must be at least 1 (the flow schema)"),
        (1.5, "it must be a whole number, not a number (the flow schema)"),
        ("2", "it must be a whole number, not a string (the flow schema)"),
    ],
    ids=["zero", "negative", "fraction", "string"],
)
def test_anything_but_a_whole_number_from_1_is_refused_naming_its_path(
    visits: object, rule: str
) -> None:
    """spec: step-visits, "A step's visits of 0"."""
    assert _problems({"performer": "writer", "visits": visits}) == [(VISITS, rule)]


def test_a_reference_inside_a_loop_to_a_step_after_it_is_still_refused() -> None:
    """spec: step-references, "Inside the loop, a step after it is still refused" (step-loops
    design D5): a loop doesn't make a later step earlier."""
    ask = {"headline": "Again?", "synopsis": "It waited.", "answer": {"type": "yes-no"}}
    flow: dict[str, Any] = {
        "start": "write",
        "steps": {
            "write": {
                "tool": "wait",
                "with": {"for": {"step": "review", "output": "for"}},
                "next": "review",
            },
            "review": {"tool": "wait", "with": {"for": "0s"}, "next": "check"},
            "check": {"tool": "ask", "with": ask, "next": {"yes": "land", "no": "write"}},
        },
    }
    found = [(p.path, p.rule) for p in problems({"flows": {"post": flow}})]
    assert found == [
        (
            ("flows", "post", "steps", "write", "with", "for"),
            "step write (wait)'s with.for: review isn't before write on the path from start, and a "
            "reference names a step before it",
        )
    ]
