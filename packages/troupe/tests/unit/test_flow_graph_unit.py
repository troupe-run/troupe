"""A flow's steps as a graph: its ``start``, each step's exits and their routes, every step reached
and no cycle, checked through config's ``problems`` (spec: flows, "A flow of several steps names its
first with start", "A step's next names the step its done exit goes on to", "Every step is reached
from start, and no step reaches itself"; flow-steps-map design D1, D11; step-exits design D1)."""

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from troupe.core.config import flow_graph
from troupe.core.config.flow_graph import choosable, dominates, exits_of, order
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
    assert order(flow) == ["tidy"]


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
            "nothing reaches step review from start: write (the steps it reaches: write)",
            "Route a step's exit to review, or unset flows.post.steps.review.",
            (START, _step("review", "next"), _step("write", "next")),
        ),
        (
            _step("write", "next"),
            "step write's next names reveiw, which isn't one of the flow's steps or a built-in "
            "end: the edge write → reveiw goes nowhere (its steps: review, write; the ends: land, "
            "discard, stop)",
            "Set flows.post.steps.write.next to one of its steps or ends, or unset it to land the "
            "work after it.",
            (),
        ),
    ]


def test_a_list_in_next_is_refused_saying_an_exit_names_one_step_or_end() -> None:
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
            "step write's next is a list: an exit names one step or end, never a list",
            "Set flows.post.steps.write.next to one of its flow's steps (review, test, write) or "
            "a built-in end (land, discard, stop), or to a map from each exit to one.",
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
            "nothing reaches step review from start: write (the steps it reaches: write)",
            "Route a step's exit to review, or unset flows.post.steps.review.",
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
            "Unset or change one of the cycle's exits: flows.post.steps.review.next",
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


# Named exits (step-exits design D1)

REVIEW: dict[str, Any] = {
    "start": "write",
    "steps": {
        "write": {"performer": "writer", "next": "review"},
        "review": {
            "performer": "reviewer",
            "next": {"approve": "land", "amend": "fix", "reject": "discard"},
        },
        "fix": {"performer": "writer"},
    },
}


def test_named_exits_are_accepted_and_read_in_the_order_written() -> None:
    """spec: flows, "Named exits"."""
    assert problems(_config(REVIEW)) == []
    review = REVIEW["steps"]["review"]
    assert exits_of(review) == {
        "approve": "land",
        "amend": "fix",
        "reject": "discard",
        "failed": None,
        "timeout": None,
    }
    assert choosable(review) == ["approve", "amend", "reject"]


def test_a_plain_next_is_the_single_exit_done() -> None:
    assert exits_of({"next": "review"}) == {"done": "review", "failed": None, "timeout": None}
    assert exits_of({}) == {"done": "land", "failed": None, "timeout": None}


def test_a_map_routing_only_failed_keeps_done_which_lands() -> None:
    """spec: flows, "Only failed routed"."""
    assert exits_of({"next": {"failed": "fix"}}) == {
        "done": "land",
        "failed": "fix",
        "timeout": None,
    }
    assert choosable({"next": {"failed": "fix"}}) == ["done"]


def test_a_step_reached_only_on_a_branch_is_reached() -> None:
    """spec: flows, "A step reached only on a branch"."""
    assert order(REVIEW) == ["write", "review", "fix"]
    assert flow_graph.reached(REVIEW) == {"write", "review", "fix"}


def test_an_exit_naming_no_step_or_end_is_refused_at_its_key() -> None:
    flow = {
        "start": "review",
        "steps": {"review": {"performer": "reviewer", "next": {"approve": "lnad"}}},
    }
    [problem] = problems(_config(flow))
    assert problem.path == _step("review", "next", "approve")
    assert problem.rule == (
        "step review's exit approve names lnad, which isn't one of the flow's steps or a "
        "built-in end: the edge review → (approve) lnad goes nowhere (its steps: review; the "
        "ends: land, discard, stop)"
    )
    assert problem.fix == "Set flows.post.steps.review.next.approve to one of its steps or ends."


def test_a_cycle_through_a_named_exit_names_the_exit() -> None:
    """spec: flows, "A cycle"."""
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": "review"},
            "review": {"performer": "reviewer", "next": {"approve": "land", "amend": "write"}},
        },
    }
    [problem] = problems(_config(flow))
    assert problem.path == _step("review", "next", "amend")
    assert problem.rule.startswith("the steps go round in a cycle, write → review → (amend) write:")
    assert problem.related == (_step("write", "next"), _step("review", "next", "amend"))


def test_an_exit_routed_to_nothing_is_refused_naming_the_ends_and_the_steps() -> None:
    """spec: flows, "An exit routed to nothing"."""
    flow = {
        "start": "review",
        "steps": {"review": {"performer": "reviewer", "next": {"approve": ""}}},
    }
    [problem] = problems(_config(flow))
    assert problem.path == _step("review", "next", "approve")
    assert problem.rule == (
        "step review's exit approve is routed to nothing: an exit names one step or end"
    )
    assert problem.fix == (
        "Set flows.post.steps.review.next.approve to one of its flow's steps (review) or a "
        "built-in end (land, discard, stop), or unset it."
    )


def test_a_wait_with_a_named_exit_is_refused() -> None:
    """spec: flows, "A wait with a named exit"."""
    flow = {"steps": {"pause": {"tool": "wait", "with": {"for": "1m"}, "next": {"over": "land"}}}}
    [problem] = problems(_config(flow, "pause-flow"))
    assert problem.path == ("flows", "pause-flow", "steps", "pause", "next", "over")
    assert (
        problem.rule
        == "step pause (wait) has the exit over: a wait takes only done, failed and timeout"
    )


# Properties over branching flows


@st.composite
def branching(draw: st.DrawFn) -> dict[str, Any]:
    """A flow of one to four steps whose exits route to steps, ends, or a step it lacks: accepted
    and refused flows are both drawn, with branches and cycles."""
    ids = draw(st.permutations(IDS).map(list))[: draw(st.integers(1, len(IDS)))]
    routes = st.sampled_from([*ids, "land", "discard", "stop", GHOST])
    steps: dict[str, Any] = {}
    for sid in ids:
        names = draw(
            st.lists(
                st.sampled_from(["done", "approve", "amend", "failed"]), max_size=3, unique=True
            )
        )
        step: dict[str, Any] = {"performer": "writer"}
        if names:
            step["next"] = {name: draw(routes) for name in names}
        steps[sid] = step
    return {"start": ids[0], "steps": steps}


def _paths(flow: dict[str, Any], to: str) -> list[list[str]]:
    """Every path from start to ``to``, by brute force: the oracle ``dominates`` is checked
    against."""
    steps = flow["steps"]
    found: list[list[str]] = []

    def walk(at: str, trail: list[str]) -> None:
        if at in trail:
            return
        trail = [*trail, at]
        if at == to:
            found.append(trail)
            return
        for _, onward in flow_graph.edges(steps[at], steps):
            walk(onward, trail)

    walk(flow["start"], [])
    return found


@settings(max_examples=300)
@given(branching())
def test_an_accepted_branching_flow_reaches_every_step_and_no_walk_meets_one_twice(
    flow: dict[str, Any],
) -> None:
    if problems(_config(flow)):
        return
    assert flow_graph.reached(flow) == set(flow["steps"])
    ranked = order(flow)
    assert sorted(ranked) == sorted(flow["steps"])
    for sid in ranked:
        for _, to in flow_graph.edges(flow["steps"][sid], flow["steps"]):
            assert ranked.index(sid) < ranked.index(to)


@settings(max_examples=300)
@given(branching(), st.sampled_from(IDS), st.sampled_from(IDS))
def test_dominates_agrees_with_every_path(flow: dict[str, Any], earlier: str, later: str) -> None:
    if earlier not in flow["steps"] or later not in flow["steps"]:
        return
    paths = _paths(flow, later)
    expected = earlier != later and bool(paths) and all(earlier in p[:-1] for p in paths)
    assert dominates(flow, earlier, later) == expected


def test_failed_or_timeout_routed_to_land_is_refused_as_work_that_never_lands() -> None:
    """#897 Q9 (2026-12-22): a failed or timed-out step lands nothing (spec: flows, "A failed or
    timed-out exit never lands")."""
    flow = {
        "start": "write",
        "steps": {
            "write": {"performer": "writer", "next": {"done": "land", "failed": "land"}},
        },
    }
    [(path, rule, fix, _)] = _found(flow)
    assert path == _step("write", "next", "failed")
    assert rule == (
        "step write's exit failed names land: a failed or timed-out step's work never lands"
    )
    assert fix == "troupe config set flows.post.steps.write.next.failed <step, discard or stop>"


def test_failed_or_timeout_routed_to_discard_or_stop_is_valid() -> None:
    flow = {
        "steps": {
            "write": {"performer": "writer", "next": {"failed": "stop", "timeout": "discard"}}
        }
    }
    assert _found(flow) == []
