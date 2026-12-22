"""A wait-for step's time limit: its timeout beside tool:, checked when the flow is set, resolved
into the event cue when the step starts, and taking the step's timeout exit once resume finds it
overdue (spec: wait-for, "A wait-for can have a time limit that fails its step", "A wait-for whose
limit fails its step exits timeout"; wait-for design D9; step-exits design D9). The source is a
fake: no test calls GitHub."""

import zoneinfo
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from flowmaps import as_map
from resumetesting import Theatre, files_theatre, wait
from sourcetesting import FakeSource
from troupe.core.client import messages as m
from troupe.core.config.kinds import check, problems
from troupe.core.questions.limits import Layer, Layers
from troupe.core.runs.resume import resume
from troupe.core.sources.observe import Observation
from troupe.core.tools import cues, wait_for
from troupe.core.tools import inputs as tools_inputs

WRITER: dict[str, Any] = {
    "runner": "scripted",
    "options": {"script": {"steps": [{"exit": 0}]}},
    "expect": [],
    "workspace": "worktree",
}
WITH = {"source": "github", "pr": 12, "transition": "merged"}
ON_TIMEOUT = (
    "step wait-for's onTimeout: a step's deadline takes its timeout exit, which next can route"
)


def step(**limit: object) -> dict[str, Any]:
    return {"tool": "wait-for", **limit, "with": WITH}


def config(*steps: dict[str, Any]) -> dict[str, Any]:
    return {"actors": {"writer": WRITER}, "flows": {"release": as_map(steps)}}


def rules(*steps: dict[str, Any]) -> list[str]:
    return [p.rule for p in problems(config(*steps))]


# Set: the settings and their refusals


@pytest.mark.parametrize("timeout", ["90s", "1h30m", "2d", "never"])
def test_a_wait_for_step_takes_a_timeout(timeout: str) -> None:
    check(config(step(timeout=timeout)))
    check(config(step(timeout=timeout, next={"done": "land", "timeout": "discard"})))


@pytest.mark.parametrize("on_timeout", ["fail", "recommendation", "later"])
def test_any_on_timeout_is_refused_once_saying_its_deadline_takes_its_timeout_exit(
    on_timeout: str,
) -> None:
    # spec: wait-for, "Recommendation refused" (step-exits design D9).
    assert rules(step(timeout="1h", onTimeout=on_timeout)) == [ON_TIMEOUT]
    assert rules(step(onTimeout=on_timeout)) == [ON_TIMEOUT]


def test_its_fix_unsets_it_and_routes_the_timeout_exit() -> None:
    [refused] = problems(config(step(onTimeout="fail")))
    assert refused.path == ("flows", "release", "steps", "wait-for", "onTimeout")
    assert refused.fix == (
        "Unset flows.release.steps.wait-for.onTimeout, and route the exit: troupe config set "
        "flows.release.steps.wait-for.next.timeout <step or end>"
    )


@pytest.mark.parametrize("timeout", ["0s", "soon", "-5m"])
def test_a_timeout_that_isnt_a_duration_longer_than_zero_is_refused_naming_the_step(
    timeout: str,
) -> None:
    [refused] = problems(config(step(timeout=timeout)))
    assert refused.rule.startswith("step wait-for's timeout ")
    assert refused.path == ("flows", "release", "steps", "wait-for", "timeout")
    assert f"timeout {timeout}" not in refused.rule  # never repeated
    assert refused.fix.endswith("or unset it for no limit.")


def test_a_time_limit_inside_with_is_an_input_wait_for_doesnt_take() -> None:
    found = rules({"tool": "wait-for", "with": {**WITH, "timeout": "1h"}})
    assert found == [
        "step wait-for's with.timeout: wait-for doesn't take timeout (it takes source, pr, "
        "transition, repo)"
    ]


# Start: the limit resolved into the cue


NOW = datetime(2026, 12, 5, 10, 42, 7, 500_000, tzinfo=UTC)
SYDNEY = zoneinfo.ZoneInfo("Australia/Sydney")


def started(limits: Layers) -> cues.Pause:
    given = tools_inputs("wait-for", WITH, NOW, lambda: SYDNEY)
    observed = Observation(
        source="github",
        subject={"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"},
        outcome="not-yet",
        transition="merged",
        state={"status": "open", "observedAt": "2026-12-05T10:42:07Z"},
        event=None,
    )
    context = cues.ToolContext(NOW, lambda: SYDNEY, None, "p", limits=limits, observed=observed)
    paused = wait_for.start(given, context)
    assert isinstance(paused, cues.Pause)
    return paused


def test_with_no_limit_the_cue_has_none() -> None:
    assert started(Layers()).cue == cues.EventCue("github", 12, "merged", "troupe-run/troupe")
    assert started(Layers(Layer("never"))).cue.limit is None  # type: ignore[union-attr]


def test_the_limit_runs_from_the_start_to_the_second_in_the_machines_zone() -> None:
    cue = started(Layers(Layer("1h"), exits=True)).cue
    assert isinstance(cue, cues.EventCue)
    assert cue.limit is not None
    assert cue.limit.until == datetime(2026, 12, 5, 22, 42, 7, tzinfo=SYDNEY)
    assert cue.limit.until.utcoffset() == timedelta(hours=11)
    # A wait-for step's deadline takes its timeout exit: its limit says nothing else (D9).
    assert cue.limit.settings.on_timeout is None
    assert cue.limit.settings.on_timeout_source is None
    assert cues.read_cue(cue.to_data()) == cue


def test_an_agents_call_fails_the_step_by_default() -> None:
    cue = started(Layers(Layer("1h"))).cue
    assert isinstance(cue, cues.EventCue)
    assert cue.limit is not None
    assert (cue.limit.settings.on_timeout, cue.limit.settings.on_timeout_source) == (
        "fail",
        "default",
    )
    assert cues.read_cue(cue.to_data()) == cue


def test_a_layer_that_takes_the_recommendation_is_a_fault() -> None:
    with pytest.raises(ValueError, match="only fails the step"):
        started(Layers(Layer("1h", "recommendation")))


# A flow: the limit, and only the step's


@pytest.fixture
def theatre(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Theatre:
    return files_theatre(tmp_path, monkeypatch)


@pytest.fixture
def github(theatre: Theatre) -> FakeSource:
    fake = FakeSource(lambda: theatre.now)
    theatre.sources = fake.checkers
    fake.open(12)
    return fake


def test_the_theatres_question_limits_dont_limit_a_wait_for(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.configure(["theatre", "questions"], {"timeout": "10m", "onTimeout": "recommendation"})
    theatre.flow("ship", [step(), wait(10)])
    paused = theatre.perform("ship")
    assert "limit" not in theatre.event(paused.run_id, "Run.Paused")["cue"]


def test_the_steps_limit_is_recorded_in_the_cue(theatre: Theatre, github: FakeSource) -> None:
    theatre.flow("ship", [step(timeout="2h"), wait(10)])
    paused = theatre.perform("ship")
    limit = theatre.event(paused.run_id, "Run.Paused")["cue"]["limit"]
    assert limit["timeout"] == 7200
    assert limit["timeoutSource"] == "step"
    assert "onTimeout" not in limit


def test_resume_before_the_deadline_is_still_waiting(theatre: Theatre, github: FakeSource) -> None:
    theatre.flow("ship", [step(timeout="2h"), wait(10)])
    paused = theatre.perform("ship")
    theatre.now += timedelta(hours=1)
    refused = theatre.refused(resume, m.ResumeRequest.from_data({"run": paused.run_id}))
    assert refused.code == "performance.still-waiting"


def test_resume_past_the_deadline_exits_timeout_and_ends_the_performance_timed_out(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.flow("ship", [step(timeout="2h"), wait(10)])
    paused = theatre.perform("ship")
    theatre.now += timedelta(hours=2)
    theatre.resume(paused.run_id)
    ended = theatre.event(paused.run_id, "Run.Ended")
    assert ended["outcome"] == {"outcome": "failed"}
    # spec: wait-for, "Still open after the deadline"
    exited = theatre.event(paused.run_id, "Run.Exited")
    assert (exited["exit"], "reason" in exited) == ("timeout", False)
    ended = theatre.event(paused.performance_id, "Performance.Ended")
    assert ended["outcome"] == "timed-out"
    assert "wait-for.timed-out" in theatre.notices()
    topics = theatre.topics(paused.run_id)
    assert topics.count("Run.Observed") == 2


def test_a_timeout_routed_on_starts_the_step_it_names(theatre: Theatre, github: FakeSource) -> None:
    # spec: wait-for, "A timeout routed".
    chase = {**wait(10), "id": "chase"}
    theatre.flow(
        "ship",
        [
            step(timeout="2h", next={"done": "deploy", "timeout": "chase"}),
            {**wait(5), "id": "deploy", "next": "land"},
            chase,
        ],
    )
    paused = theatre.perform("ship")
    theatre.now += timedelta(hours=2)
    carried = theatre.resume(paused.run_id).carried_on
    assert theatre.event(paused.run_id, "Run.Exited")["exit"] == "timeout"
    assert carried.run is not None
    assert (carried.run.step, carried.run.seq, carried.run.state) == ("chase", 2, "waiting")


def test_a_merge_seen_past_the_deadline_still_carries_on(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.flow("ship", [step(timeout="2h"), wait(10)])
    paused = theatre.perform("ship")
    theatre.now += timedelta(hours=3)
    github.merge(12, by="ada", at="2026-12-11T08:31:00Z")
    carried = theatre.resume(paused.run_id).carried_on
    # spec: wait-for, "Merged, seen after the deadline": it ends with its output, exits done,
    # and the next step starts.
    ended = theatre.event(paused.run_id, "Run.Ended")
    assert ended["outcome"] == {"outcome": "succeeded"}
    assert ended["output"]
    assert theatre.event(paused.run_id, "Run.Exited")["exit"] == "done"
    assert carried.run is not None
    assert (carried.run.seq, carried.run.state) == (2, "waiting")


# Status: the limit ends the wait-for's line (design D10)


CUE: dict[str, Any] = {
    "kind": "event",
    "source": "github",
    "subject": {"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"},
    "transition": "merged",
}
LAST = {"status": "open", "observedAt": "2026-12-05T10:42:00Z"}
LIMIT = {"timeout": 7200, "timeoutSource": "step", "until": "2026-12-05T12:42:00Z"}
"""A wait-for step's limit, whose deadline takes its timeout exit (step-exits design D9)."""
CALLS = {**LIMIT, "onTimeout": "fail", "onTimeoutSource": "default"}
"""An agent's wait-for call's limit, which fails the step."""


def test_status_says_until_when_and_that_it_then_exits_timeout() -> None:
    from troupe.cli.render import event_said

    said = event_said(CUE | {"limit": LIMIT}, LAST, datetime(2026, 12, 5, 11, 0, tzinfo=UTC))
    assert said == (
        "waiting for PR #12 to merge (open, checked 10:42, until 12:42, then exits timeout)"
    )


def test_status_says_overdue_since_when_and_that_resume_fails_an_agents_call() -> None:
    from troupe.cli.render import event_said

    said = event_said(CUE | {"limit": CALLS}, None, datetime(2026, 12, 5, 13, 0, tzinfo=UTC))
    assert said == (
        "waiting for PR #12 to merge (not checked yet, overdue since 12:42: resume fails the step)"
    )


def test_status_without_a_limit_says_only_the_last_check() -> None:
    from troupe.cli.render import event_said

    now = datetime(2026, 12, 5, 11, 0, tzinfo=UTC)
    assert event_said(CUE, LAST, now) == "waiting for PR #12 to merge (open, checked 10:42)"


def test_status_carries_the_limit_from_the_record(theatre: Theatre, github: FakeSource) -> None:
    from troupe.core.runs.queries import status

    theatre.flow("ship", [step(timeout="2h"), wait(10)])
    theatre.perform("ship")
    result = theatre.call(status, m.StatusRequest.from_data({}))
    [performance] = result.performances
    assert performance.cue is not None
    assert performance.cue.limit["timeout"] == 7200
    assert len(github.asked) == 1  # the start's check: status asks nothing


# The theatre's and an actor's waitFor (wait-for design D9; owner question 2: A, 2026-12-10)

WAIT_FOR_RECOMMENDATION = (
    "it's recommendation: a wait-for has no recommendation to take; onTimeout takes only fail"
)


def _waiting_actor(settings: dict[str, Any]) -> dict[str, Any]:
    return {"actors": {"writer": {**WRITER, "tools": ["wait-for"], "waitFor": settings}}}


def _found(whole: dict[str, Any]) -> list[tuple[tuple[str, ...], str, str]]:
    return [(p.path, p.rule, p.fix) for p in problems(whole, touched=())]


def test_the_theatres_and_an_actors_wait_for_settings_are_valid_never_on_the_actors() -> None:
    check({"theatre": {"waitFor": {"timeout": "2d", "onTimeout": "fail"}}})
    check(_waiting_actor({"timeout": "never", "onTimeout": "fail"}))
    check(_waiting_actor({"timeout": "90s"}))


def test_a_theatre_wait_for_never_is_refused_naming_its_path() -> None:
    [(path, rule, fix)] = _found({"theatre": {"waitFor": {"timeout": "never"}}})
    assert path == ("theatre", "waitFor", "timeout")
    assert rule.startswith("it can't be never")
    assert fix.endswith("or unset it for no limit.")


def test_an_actors_wait_for_timeout_that_isnt_a_duration_is_refused_naming_never() -> None:
    [(path, rule, fix)] = _found(_waiting_actor({"timeout": "soon"}))
    assert path == ("actors", "writer", "waitFor", "timeout")
    assert rule.startswith("it isn't a duration")
    assert "or never for no limit" in rule
    assert fix.endswith("or unset it for the theatre's.")
    assert "soon" not in rule + fix


@pytest.mark.parametrize(
    ("whole", "path"),
    [
        (
            {"theatre": {"waitFor": {"onTimeout": "recommendation"}}},
            ("theatre", "waitFor", "onTimeout"),
        ),
        (
            _waiting_actor({"timeout": "1h", "onTimeout": "recommendation"}),
            ("actors", "writer", "waitFor", "onTimeout"),
        ),
    ],
)
def test_a_wait_for_recommendation_is_refused_once_at_every_layer(
    whole: dict[str, Any], path: tuple[str, ...]
) -> None:
    from troupe.core.config_paths import shown

    assert _found(whole) == [
        (path, WAIT_FOR_RECOMMENDATION, f"Set {shown(path)}=fail, or unset it.")
    ]


def test_a_wait_for_group_takes_no_other_field() -> None:
    [(path, _, _)] = _found({"theatre": {"waitFor": {"to": "director"}}})
    assert path == ("theatre", "waitFor", "to")
    [(path, _, _)] = _found(_waiting_actor({"grace": "1h"}))
    assert path[:3] == ("actors", "writer", "waitFor")


def test_the_theatres_wait_for_limit_limits_a_flows_wait_for_step(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.configure(["theatre", "waitFor"], {"timeout": "1h"})
    theatre.flow("ship", [step(), wait(10)])
    paused = theatre.perform("ship")
    limit = theatre.event(paused.run_id, "Run.Paused")["cue"]["limit"]
    assert (limit["timeout"], limit["timeoutSource"]) == (3600, "theatre")
    assert "onTimeout" not in limit  # its deadline takes its timeout exit (step-exits D9)


def test_the_steps_limit_wins_over_the_theatres_wait_for(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.configure(["theatre", "waitFor"], {"timeout": "1h", "onTimeout": "fail"})
    theatre.flow("ship", [step(timeout="2h"), wait(10)])
    paused = theatre.perform("ship")
    limit = theatre.event(paused.run_id, "Run.Paused")["cue"]["limit"]
    assert (limit["timeout"], limit["timeoutSource"]) == (7200, "step")
    assert "onTimeoutSource" not in limit  # the theatre's onTimeout is an agent's call's


def test_a_steps_never_is_no_limit_whatever_the_theatres_wait_for_sets(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.configure(["theatre", "waitFor"], {"timeout": "1h"})
    theatre.flow("ship", [step(timeout="never"), wait(10)])
    paused = theatre.perform("ship")
    assert "limit" not in theatre.event(paused.run_id, "Run.Paused")["cue"]
