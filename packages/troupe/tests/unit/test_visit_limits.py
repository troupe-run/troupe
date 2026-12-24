"""Each step's visit limit, the stop it makes, and a run's visit counted from its performance's runs
(spec: step-visits, "Every step has a visit limit", "The visit past the limit doesn't run", "Each
run of a step is a visit, numbered from 1"; step-loops design D1 to D3, D6)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from troupe.core.runs import visits
from troupe.core.runs.exits import DONE, FAILED, TIMEOUT, Exited, limited
from troupe.core.runs.routes import Routes
from troupe.core.runs.visit_limits import (
    VisitLimit,
    VisitStop,
    past,
    stop_of,
    visit_limit,
)
from troupe.core.settings import SettingCount

DEFAULT = SettingCount("step_visits", 10, "default")


# D1: the lower of the step's visits and the setting wins


@pytest.mark.parametrize(
    ("own", "setting", "expected"),
    [
        (None, DEFAULT, VisitLimit(10, "default")),
        (None, SettingCount("step_visits", 5, "env"), VisitLimit(5, "env")),
        (3, DEFAULT, VisitLimit(3, "step")),
        (8, SettingCount("step_visits", 5, "env"), VisitLimit(5, "env")),
        (5, SettingCount("step_visits", 5, "env"), VisitLimit(5, "step")),
        (12, DEFAULT, VisitLimit(10, "default")),
    ],
    ids=["neither", "env", "step-lower", "env-lower", "tie-names-step", "default-lower"],
)
def test_the_lower_of_the_steps_visits_and_the_setting_wins_with_its_source(
    own: int | None, setting: SettingCount, expected: VisitLimit
) -> None:
    step: dict[str, Any] = {"performer": "writer"} if own is None else {"visits": own}
    assert visit_limit(step, setting) == expected


@given(st.integers(1, 50), st.integers(1, 50), st.sampled_from(["env", "default"]))
def test_a_limit_is_never_above_the_setting_nor_the_step(own: int, value: int, source: str) -> None:
    found = visit_limit({"visits": own}, SettingCount("step_visits", value, source))  # type: ignore[arg-type]
    assert found.limit == min(own, value)
    assert found.source == ("step" if own <= value else source)


def test_a_limit_reads_back_as_recorded_and_refuses_an_unknown_source() -> None:
    assert VisitLimit.of_data(VisitLimit(3, "step").to_data()) == VisitLimit(3, "step")
    with pytest.raises(ValueError, match="step, env or default"):
        VisitLimit.of_data({"limit": 3, "source": "policy"})


# D2, D3: the stop, and where the routing step goes after it

LIMITS = {
    "write": VisitLimit(10, "default"),
    "review": VisitLimit(10, "default"),
    "escalate": VisitLimit(1, "step"),
}
ROUTES: dict[str, str | None] = {"approve": "land", "amend": "write", "failed": "escalate"}


def _route(routes: dict[str, str | None]) -> Any:  # noqa: ANN401 - a RouteOf
    return lambda exit_: routes.get(exit_)


def test_an_exit_to_a_step_with_visits_to_spare_meets_no_stop() -> None:
    assert stop_of("amend", _route(ROUTES), {"write": 9}, LIMITS) is None


def test_an_exit_to_an_end_meets_no_stop() -> None:
    assert stop_of("approve", _route(ROUTES), {"write": 10}, LIMITS) is None


def test_ten_amends_stop_at_write_naming_visit_11_the_limit_and_the_choice() -> None:
    """spec: step-visits, "Ten amends"."""
    stop = stop_of("amend", _route(ROUTES), {"write": 10, "review": 10}, LIMITS)
    assert stop == VisitStop("write", 11, VisitLimit(10, "default"), "amend")
    exited = limited(Exited("amend", "the intro repeats itself"), stop)
    assert exited.to_data() == {
        "exit": "failed",
        "reason": "visit-limit",
        "visitLimit": {"step": "write", "visit": 11, "limit": 10, "chose": "amend"},
    }


def test_no_stop_leaves_the_exit_as_it_was() -> None:
    assert limited(Exited("amend", "why"), None) == Exited("amend", "why")


def _routes(failed: str | None, had: dict[str, int]) -> Routes:
    """``review``'s exits ``ROUTES``, its ``failed`` to ``failed``, each step having had ``had``."""
    steps = {
        "write": {DONE: "review", FAILED: None, TIMEOUT: None},
        "review": {**ROUTES, FAILED: failed, TIMEOUT: None},
        "escalate": {DONE: "land", FAILED: None, TIMEOUT: None},
    }
    return Routes("write", steps, frozenset(steps), limits=LIMITS).having(had)


def test_after_a_stop_the_failed_route_is_taken() -> None:
    """spec: step-visits, "A failed exit routed on"."""
    routes = _routes("escalate", {"write": 10, "review": 10})
    assert routes.stop("review", "amend") == VisitStop("write", 11, LIMITS["write"], "amend")
    assert routes.taken("review", "amend") == FAILED
    assert routes.goes_on("review", FAILED) == "escalate"


@pytest.mark.parametrize(
    ("failed", "had"),
    [(None, {"write": 10}), ("write", {"write": 10}), ("escalate", {"write": 10, "escalate": 1})],
    ids=["unrouted", "to-the-same-step", "to-another-past-its-limit"],
)
def test_after_a_stop_a_failed_route_unrouted_or_past_its_limit_ends_the_flow(
    failed: str | None, had: dict[str, int]
) -> None:
    """spec: step-visits, "A failed exit routed past its limit too"."""
    routes = _routes(failed, {**had, "review": 10})
    assert routes.taken("review", "amend") == FAILED
    assert routes.route("review", FAILED) is None
    assert routes.goes_on("review", FAILED) is None
    assert routes.reach("review", FAILED) == "none"


def test_a_route_with_visits_to_spare_is_taken_as_planned() -> None:
    routes = _routes("escalate", {"write": 9, "review": 9})
    assert routes.stop("review", "amend") is None
    assert routes.taken("review", "amend") == "amend"
    assert routes.goes_on("review", "amend") == "write"
    assert routes.planned("review", "amend") == routes.route("review", "amend")


@given(
    had=st.dictionaries(st.sampled_from(["write", "review", "escalate"]), st.integers(0, 12)),
    chose=st.sampled_from(["approve", "amend", FAILED]),
    failed=st.sampled_from([None, "write", "escalate", "land"]),
)
def test_the_exit_taken_goes_only_to_an_end_or_a_step_with_a_visit_to_spare(
    had: dict[str, int], chose: str, failed: str | None
) -> None:
    routes = _routes(failed, had)
    taken = routes.taken("review", chose)
    assert taken == (FAILED if routes.stop("review", chose) is not None else chose)
    following = routes.goes_on("review", taken)
    if following is not None:
        assert had.get(following, 0) < LIMITS[following].limit


def test_a_stop_is_said_naming_the_choice_the_step_its_limit_and_its_source() -> None:
    """spec: step-visits, "Said on standard error"."""
    stop = VisitStop("write", 11, VisitLimit(10, "env"), "amend")
    assert stop.said("review", "post") == (
        "step review chose its exit amend, which goes to step write, but write has already run "
        "10 times in this performance, its visit limit (set by TROUPE_SETTING_STEP_VISITS). So "
        "write doesn't run again, and review takes its failed exit instead (reason visit-limit)"
    )


def test_a_stop_by_the_steps_own_limit_names_the_command_that_raises_it() -> None:
    """For someone who knows none of the design: what set it, and each command to run."""
    stop = VisitStop("write", 3, VisitLimit(2, "step"), "amend")
    notice = stop.notice("review", "post", "56a1ebca-2a7d-4177-9904-8e6ba235c96d")
    assert "(set by write's visits in the flow post)" in notice.problem
    assert notice.fix == (
        "To let write run more times, raise its limit: troupe config set "
        "flows.post.steps.write.visits <n> (TROUPE_SETTING_STEP_VISITS, 10 unless you set it, "
        "still caps it). To send the work somewhere else when the limit stops the loop, route "
        "review's failed exit: troupe config set flows.post.steps.review.next.failed <step, "
        "discard or stop>. troupe status 56a1ebca shows where the performance is now."
    )


@given(st.integers(0, 12), st.integers(1, 12))
def test_a_step_is_past_its_limit_exactly_when_it_has_had_that_many(had: int, limit: int) -> None:
    assert past("write", {"write": had}, {"write": VisitLimit(limit, "step")}) == (had >= limit)


# D6: a visit is counted from its performance's runs


def _started(step: str, seq: int) -> dict[str, Any]:
    return {"step": step, "seq": seq}


def test_visits_are_numbered_per_step_in_the_order_its_runs_started() -> None:
    runs = [_started(s, i) for i, s in enumerate(["write", "review", "write", "review"], 1)]
    assert [visits.visit_of(r, runs) for r in runs] == [1, 1, 2, 2]
    assert visits.visits_had(runs) == {"write": 2, "review": 2}


def test_a_step_is_named_with_its_visit_from_the_second() -> None:
    assert visits.named("write", 1) == "write"
    assert visits.named("write", 2) == "write (visit 2)"


@given(st.lists(st.sampled_from(["write", "review", "publish"]), min_size=1, max_size=12))
def test_each_steps_visits_run_1_to_its_count(order: list[str]) -> None:
    runs = [_started(s, i) for i, s in enumerate(order, 1)]
    for step in set(order):
        mine = [visits.visit_of(r, runs) for r in runs if r["step"] == step]
        assert mine == list(range(1, order.count(step) + 1))


# D5: a reference to a step visited more than once reads its latest visit


def test_a_reference_reads_the_latest_visits_output() -> None:
    """spec: step-references, "A reference to a step visited more than once reads its latest
    visit"."""
    from troupe.core.runs.briefs import Earlier
    from troupe.core.runs.tool_runs import _recorded_outputs

    def draft(index: int, title: str) -> Earlier:
        return Earlier(
            index, "writer", "succeeded", (), None, None, [], step_id="draft",
            outputs={"title": {"type": "text", "value": title}},
        )  # fmt: skip

    review = Earlier(2, "editor", "succeeded", (), None, None, [], step_id="review", outputs={})
    found = _recorded_outputs([draft(1, "First"), review, draft(3, "Second")])
    assert found["draft"] == {"title": {"type": "text", "value": "Second"}}


# D2, D3: a drive round random loops never passes a limit, and every stop is as D2 says

STEPS = ("a", "b", "c")
TARGETS = (*STEPS, "land", "discard", None)


@st.composite
def _looping(draw: st.DrawFn) -> Routes:
    exits = {
        sid: {name: draw(st.sampled_from(TARGETS)) for name in ("done", "again", FAILED, TIMEOUT)}
        for sid in STEPS
    }
    limits = {sid: VisitLimit(draw(st.integers(1, 3)), "step") for sid in STEPS}
    return Routes("a", exits, frozenset(STEPS), limits=limits)


@given(routes=_looping(), data=st.data())
def test_a_drive_round_loops_never_passes_a_limit(routes: Routes, data: st.DataObject) -> None:
    had: dict[str, int] = {}
    following: str | None = routes.start
    while following is not None:
        had[following] = had.get(following, 0) + 1
        assert had[following] <= routes.limits[following].limit
        at = routes.having(had)
        chose = data.draw(st.sampled_from(["done", "again", FAILED, TIMEOUT]))
        stop = at.stop(following, chose)
        taken = at.taken(following, chose)
        if stop is not None:
            # The stop names the step past its limit, the visit that didn't run, and the choice.
            assert taken == FAILED
            assert stop.chose == chose
            assert had[stop.step] == stop.limit.limit
            assert stop.visit == stop.limit.limit + 1
            assert at.planned(following, chose) == stop.step
        following = at.goes_on(following, taken)
