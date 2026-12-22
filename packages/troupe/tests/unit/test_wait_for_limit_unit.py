"""A wait-for step's time limit: its settings beside tool:, checked when the flow is set, resolved
into the event cue when the step starts, and failing the step once resume finds it overdue (spec:
wait-for, "A wait-for's time limit only fails the step"; wait-for design D9). The source is a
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
RECOMMENDATION = (
    "step wait-for's onTimeout is recommendation: a wait-for has no recommendation to take; "
    "onTimeout takes only fail"
)


def step(**limit: str) -> dict[str, Any]:
    return {"tool": "wait-for", **limit, "with": WITH}


def config(*steps: dict[str, Any]) -> dict[str, Any]:
    return {"actors": {"writer": WRITER}, "flows": {"release": as_map(steps)}}


def rules(*steps: dict[str, Any]) -> list[str]:
    return [p.rule for p in problems(config(*steps))]


# Set: the settings and their refusals


@pytest.mark.parametrize("timeout", ["90s", "1h30m", "2d", "never"])
def test_a_wait_for_step_takes_a_timeout_that_fails_it(timeout: str) -> None:
    check(config(step(timeout=timeout, onTimeout="fail")))
    check(config(step(timeout=timeout)))


def test_on_timeout_recommendation_is_refused_once_saying_a_wait_for_has_none_to_take() -> None:
    assert rules(step(timeout="1h", onTimeout="recommendation")) == [RECOMMENDATION]
    assert rules(step(onTimeout="recommendation")) == [RECOMMENDATION]


def test_its_fix_says_set_fail_or_unset_it() -> None:
    [refused] = problems(config(step(onTimeout="recommendation")))
    assert refused.fix == "Set flows.release.steps.wait-for.onTimeout to fail, or unset it."


@pytest.mark.parametrize("timeout", ["0s", "soon", "-5m"])
def test_a_timeout_that_isnt_a_duration_longer_than_zero_is_refused_naming_the_step(
    timeout: str,
) -> None:
    [refused] = problems(config(step(timeout=timeout)))
    assert refused.rule.startswith("step wait-for's timeout ")
    assert refused.path == ("flows", "release", "steps", "wait-for", "timeout")
    assert f"timeout {timeout}" not in refused.rule  # never repeated
    assert refused.fix.endswith("or unset it for no limit.")


def test_a_bad_timeout_and_a_recommendation_are_both_refused() -> None:
    found = rules(step(timeout="soon", onTimeout="recommendation"))
    assert found[0] == RECOMMENDATION
    assert found[1].startswith("step wait-for's timeout ")
    assert len(found) == 2


def test_an_unknown_on_timeout_is_the_schemas_refusal_naming_fail_alone() -> None:
    assert rules(step(onTimeout="later")) == ["it must be one of 'fail' (the flow schema)"]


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
    cue = started(Layers(Layer("1h"))).cue
    assert isinstance(cue, cues.EventCue)
    assert cue.limit is not None
    assert cue.limit.until == datetime(2026, 12, 5, 22, 42, 7, tzinfo=SYDNEY)
    assert cue.limit.until.utcoffset() == timedelta(hours=11)
    assert cue.limit.settings.on_timeout == "fail"
    assert cue.limit.settings.on_timeout_source == "default"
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
    assert limit["onTimeout"] == "fail"


def test_resume_before_the_deadline_is_still_waiting(theatre: Theatre, github: FakeSource) -> None:
    theatre.flow("ship", [step(timeout="2h"), wait(10)])
    paused = theatre.perform("ship")
    theatre.now += timedelta(hours=1)
    refused = theatre.refused(resume, m.ResumeRequest.from_data({"run": paused.run_id}))
    assert refused.code == "performance.still-waiting"


def test_resume_past_the_deadline_fails_the_step_and_the_performance(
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
    assert theatre.event(paused.performance_id, "Performance.Ended")["outcome"] == "failed"
    assert "wait-for.timed-out" in theatre.notices()
    topics = theatre.topics(paused.run_id)
    assert topics.count("Run.Observed") == 2


def test_a_merge_seen_past_the_deadline_still_carries_on(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.flow("ship", [step(timeout="2h"), wait(10)])
    paused = theatre.perform("ship")
    theatre.now += timedelta(hours=3)
    github.merge(12, by="ada", at="2026-12-11T08:31:00Z")
    theatre.resume(paused.run_id)
    assert theatre.event(paused.run_id, "Run.Ended")["outcome"] == {"outcome": "succeeded"}
    assert theatre.event(paused.run_id, "Run.Exited")["exit"] == "done"


# Status: the limit ends the wait-for's line (design D10)


CUE: dict[str, Any] = {
    "kind": "event",
    "source": "github",
    "subject": {"kind": "pull-request", "number": 12, "repo": "troupe-run/troupe"},
    "transition": "merged",
}
LAST = {"status": "open", "observedAt": "2026-12-05T10:42:00Z"}
LIMIT = {
    "timeout": 7200,
    "timeoutSource": "step",
    "until": "2026-12-05T12:42:00Z",
    "onTimeout": "fail",
    "onTimeoutSource": "default",
}


def test_status_says_until_when_and_that_it_then_fails_the_step() -> None:
    from troupe.cli.render import event_said

    said = event_said(CUE | {"limit": LIMIT}, LAST, datetime(2026, 12, 5, 11, 0, tzinfo=UTC))
    assert said == (
        "waiting for PR #12 to merge (open, checked 10:42, until 12:42, then fails the step)"
    )


def test_status_says_overdue_since_when_and_that_resume_fails_the_step() -> None:
    from troupe.cli.render import event_said

    said = event_said(CUE | {"limit": LIMIT}, None, datetime(2026, 12, 5, 13, 0, tzinfo=UTC))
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
    assert (limit["onTimeout"], limit["onTimeoutSource"]) == ("fail", "default")


def test_the_steps_limit_wins_over_the_theatres_wait_for(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.configure(["theatre", "waitFor"], {"timeout": "1h", "onTimeout": "fail"})
    theatre.flow("ship", [step(timeout="2h"), wait(10)])
    paused = theatre.perform("ship")
    limit = theatre.event(paused.run_id, "Run.Paused")["cue"]["limit"]
    assert (limit["timeout"], limit["timeoutSource"]) == (7200, "step")
    assert limit["onTimeoutSource"] == "theatre"


def test_a_steps_never_is_no_limit_whatever_the_theatres_wait_for_sets(
    theatre: Theatre, github: FakeSource
) -> None:
    theatre.configure(["theatre", "waitFor"], {"timeout": "1h"})
    theatre.flow("ship", [step(timeout="never"), wait(10)])
    paused = theatre.perform("ship")
    assert "limit" not in theatre.event(paused.run_id, "Run.Paused")["cue"]
