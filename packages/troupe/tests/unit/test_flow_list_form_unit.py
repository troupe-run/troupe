"""Today's list of steps, refused with the map that replaces it: each step under its ``id``, else
its actor's or tool's name, numbered on a clash, the first as ``start``, each going on to the next
(spec: flows, "The list form and a step's approvers, id and actor are refused", "A list of steps";
flow-steps-map design D10)."""

import json
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from troupe.core.config.kinds import problems

OPTIONS: dict[str, Any] = {"script": {"steps": [{"exit": 0}]}}
WRITER: dict[str, Any] = {
    "runner": "scripted",
    "options": OPTIONS,
    "expect": [],
    "workspace": "worktree",
}
ACTORS = ("writer", "reviewer", "tester")
RULE = "steps is a map of steps by id, each going on to the one its next names, not a list"


def _config(steps: object) -> dict[str, Any]:
    return {"actors": dict.fromkeys(ACTORS, WRITER), "flows": {"post": {"steps": steps}}}


def _fixed(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """The map the list's one refusal gives as its fix, read back from the fix's JSON."""
    [problem] = problems(_config(steps))
    assert problem.path == ("flows", "post", "steps")
    assert problem.rule == RULE
    assert problem.related == ()
    fixed: dict[str, Any] = json.loads(problem.fix[problem.fix.index("{") :])
    return fixed


def test_a_list_with_ids_is_fixed_by_the_map_of_its_steps_under_their_ids() -> None:
    steps = [{"id": "draft", "actor": "writer"}, {"id": "check", "actor": "reviewer"}]
    assert _fixed(steps) == {
        "start": "draft",
        "steps": {
            "draft": {"performer": "writer", "next": "check"},
            "check": {"performer": "reviewer"},
        },
    }


def test_a_list_without_ids_is_fixed_by_the_map_of_its_steps_under_their_actors() -> None:
    """spec: flows, "A list of steps": ``start: writer``, writer going on to reviewer."""
    steps = [{"actor": "writer"}, {"actor": "reviewer"}]
    [problem] = problems(_config(steps))
    assert problem.fix == (
        "Write the steps as a map, with each step's other fields (direction, with, tools, runs) "
        "as they were, its approvers on its actor, and runs.timeout as its timeout: "
        '{"start": "writer", "steps": {"writer": {"performer": "writer", "next": "reviewer"}, '
        '"reviewer": {"performer": "reviewer"}}}'
    )


def test_a_list_whose_names_clash_numbers_each_later_one() -> None:
    steps = [{"actor": "writer"}, {"actor": "reviewer"}, {"actor": "writer"}, {"tool": "wait"}]
    assert _fixed(steps) == {
        "start": "writer",
        "steps": {
            "writer": {"performer": "writer", "next": "reviewer"},
            "reviewer": {"performer": "reviewer", "next": "writer-2"},
            "writer-2": {"performer": "writer", "next": "wait"},
            "wait": {"tool": "wait"},
        },
    }


def test_a_list_of_one_step_is_fixed_by_a_map_with_no_start() -> None:
    assert _fixed([{"actor": "writer"}]) == {"steps": {"writer": {"performer": "writer"}}}


# A property: the fix's map, set in the list's place, is accepted

STEP_IDS = ("draft", "check", "writer", "reviewer")


@st.composite
def actor_steps(draw: st.DrawFn) -> dict[str, Any]:
    """A list-form actor step, named by its actor, sometimes with an id that may clash."""
    step: dict[str, Any] = {"actor": draw(st.sampled_from(ACTORS))}
    if draw(st.booleans()):
        step["id"] = draw(st.sampled_from(STEP_IDS))
    return step


@settings(max_examples=200)
@given(st.lists(actor_steps(), min_size=1, max_size=5))
def test_the_fixs_map_set_in_place_of_any_list_is_accepted(steps: list[dict[str, Any]]) -> None:
    assert problems(_config(steps)), "a list of steps is refused"
    fixed = _fixed(steps)
    assert len(fixed["steps"]) == len(steps)
    assert problems({**_config(None), "flows": {"post": fixed}}) == []
