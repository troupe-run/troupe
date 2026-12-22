"""A flow's steps as a graph: its ``start``, each step's ``next``, every step reached and no cycle,
checked through config's ``problems`` (spec: flows, "A flow of several steps names its first with
start", "A step's next names the step its done exit goes on to", "Every step is reached from start,
and no step reaches itself"; flow-steps-map design D1, D11)."""

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from troupe.core.config.flow_graph import path
from troupe.core.config.kinds import problems

OPTIONS: dict[str, Any] = {"script": {"steps": [{"exit": 0}]}}
WRITER: dict[str, Any] = {
    "runner": "scripted",
    "options": OPTIONS,
    "expect": [],
    "workspace": "worktree",
}
ACTORS: dict[str, Any] = {"writer": WRITER, "reviewer": WRITER, "tidier": WRITER}

POST = ("flows", "post")
START = (*POST, "start")


def _step(sid: str, *more: str) -> tuple[str, ...]:
    return (*POST, "steps", sid, *more)


def _config(flow: dict[str, Any], name: str = "post") -> dict[str, Any]:
    return {"actors": ACTORS, "flows": {name: flow}}


def _found(flow: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [(p.path, p.rule, p.fix, p.related) for p in problems(_config(flow))]


# Requirement: A flow of several steps names its first with start


def test_two_steps_and_no_start_are_refused_naming_the_steps_and_the_fix() -> None:
    """spec: flows, "Two steps and no start"."""
    flow = {
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "reviewer"},
        }
    }
    assert _found(flow) == [
        (
            START,
            "a flow of 2 steps says which starts it (its steps: review, write)",
            "troupe config set flows.post.start <step>",
            (),
        )
    ]


def test_one_step_and_no_start_is_accepted_and_starts_at_its_step() -> None:
    """spec: flows, "One step and no start"."""
    flow = {"steps": {"tidy": {"performer": "tidier"}}}
    assert problems(_config(flow, "tidy")) == []
    assert path(flow) == ["tidy"]


def test_a_start_naming_no_step_is_refused_naming_start_the_name_and_the_steps() -> None:
    """spec: flows, "A start naming no step"."""
    flow = {
        "start": "draft",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "reviewer"},
        },
    }
    assert _found(flow) == [
        (
            START,
            "start names draft, which isn't one of the flow's steps (its steps: review, write)",
            "Set flows.post.start to one of its steps.",
            (_step("review"), _step("write")),
        )
    ]


# Requirement: A step's next names the step its done exit goes on to


def test_a_next_naming_no_step_is_refused_naming_the_next_the_edge_and_the_steps() -> None:
    """spec: flows, "A next naming no step". The step it no longer reaches is refused too."""
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "reveiw"},
            "review": {"performer": "reviewer"},
        },
    }
    assert _found(flow) == [
        (
            _step("review"),
            "nothing reaches step review from start: write (the steps run write)",
            "Route a step's next to review, or unset flows.post.steps.review.",
            (START, _step("review", "next"), _step("write", "next")),
        ),
        (
            _step("write", "next"),
            "step write's next names reveiw, which isn't one of the flow's steps: the edge "
            "write → reveiw goes nowhere (its steps: review, write)",
            "Set flows.post.steps.write.next to one of its steps, or unset it to land the work "
            "after it.",
            (),
        ),
    ]


def test_a_list_in_next_is_refused_saying_next_names_one_step() -> None:
    """spec: flows, "A list in next"."""
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": ["review", "test"]},
            "review": {"performer": "reviewer"},
            "test": {"performer": "reviewer"},
        },
    }
    assert _found(flow) == [
        (
            _step("write", "next"),
            "step write's next is a list: next names one step, the one its done exit goes on to",
            "Set flows.post.steps.write.next to one step's id.",
            (),
        )
    ]


# Requirement: Every step is reached from start, and no step reaches itself


def test_a_step_nothing_reaches_is_refused_naming_it_and_the_start() -> None:
    """spec: flows, "A step nothing reaches"."""
    flow = {
        "start": "write",
        "steps": {"write": {"performer": "writer"}, "review": {"performer": "reviewer"}},
    }
    assert _found(flow) == [
        (
            _step("review"),
            "nothing reaches step review from start: write (the steps run write)",
            "Route a step's next to review, or unset flows.post.steps.review.",
            (START, _step("review", "next"), _step("write", "next")),
        )
    ]


def test_a_cycle_is_refused_naming_its_edges_in_order() -> None:
    """spec: flows, "A cycle": named ``write → review → write``, from the step the walk from start
    enters it at, and refused at the edge that routes back, ``review``'s next."""
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "reviewer", "next": "write"},
        },
    }
    assert _found(flow) == [
        (
            _step("review", "next"),
            "the steps go round in a cycle, write → review → write: a flow's steps can't route "
            "back yet",
            "Unset or change one of the cycle's next: flows.post.steps.review.next",
            (_step("write", "next"), _step("review", "next")),
        )
    ]


# A property: any flow the checks accept is one walk from start through every step

IDS = ("write", "review", "test", "fix")
GHOST = "ghost"


@st.composite
def graphs(draw: st.DrawFn) -> dict[str, Any]:
    """A flow of one to four steps: a chain from start, often bent by a ``next`` or ``start``
    redrawn from its steps, a step it lacks, or none, so accepted and refused flows are both
    drawn."""
    order = draw(st.permutations(IDS).map(list))[: draw(st.integers(1, len(IDS)))]
    anywhere = st.sampled_from([*order, GHOST, None])
    steps: dict[str, Any] = {}
    for at, sid in enumerate(order):
        following = order[at + 1] if at + 1 < len(order) else None
        if draw(st.integers(0, 3)) == 0:
            following = draw(anywhere)
        steps[sid] = {"performer": "writer"}
        if following is not None:
            steps[sid]["next"] = following
    flow: dict[str, Any] = {"steps": steps}
    start = order[0] if draw(st.integers(0, 3)) else draw(anywhere)
    if start is not None:
        flow["start"] = start
    return flow


def _walk(flow: dict[str, Any]) -> list[str]:
    """Each step met following ``next`` from ``start`` (or the only step), stopping at a step with
    no ``next`` or after as many steps as the flow has and one more, so a cycle shows."""
    steps = flow["steps"]
    at: str | None = flow.get("start", next(iter(steps)) if len(steps) == 1 else None)
    met: list[str] = []
    while at is not None and len(met) <= len(steps):
        met.append(at)
        at = steps[at].get("next") if at in steps else None
    return met


def test_any_accepted_flows_next_walk_from_start_visits_every_step_once() -> None:
    accepted: list[dict[str, Any]] = []

    @settings(max_examples=300)
    @given(graphs())
    def walks_every_step_once(flow: dict[str, Any]) -> None:
        if problems(_config(flow)):
            return
        accepted.append(flow)
        walked = _walk(flow)
        assert sorted(walked) == sorted(flow["steps"])
        assert len(walked) == len(set(walked))
        assert "next" not in flow["steps"][walked[-1]]

    walks_every_step_once()
    assert accepted, "no accepted flow was drawn"
