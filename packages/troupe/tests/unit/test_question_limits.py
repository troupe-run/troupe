"""A question's time limit through the layers (spec: question-limits, "A question's time limit is
set only in config", "Each limit setting resolves through the layers on its own", "A question
records its limit when it's asked"; question-timeouts design D1, D2, D5)."""

import json
import zoneinfo
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from protocol_schemas import ROOT, validator_for
from troupe.core.questions import RECORDED, limits, record
from troupe.core.questions.limits import Layer, Limit, Settings, resolve
from troupe_plugin_sdk import values

SYDNEY = zoneinfo.ZoneInfo("Australia/Sydney")


def test_no_limit_anywhere_resolves_to_no_limit() -> None:
    assert resolve(Layer(), Layer()) is None


def test_the_steps_timeout_with_no_on_timeout_fails_by_the_built_in_default() -> None:
    assert resolve(Layer("2d"), Layer()) == Settings(172800, "step", "fail", "default")


def test_the_theatres_limit_and_the_steps_choice_resolve_each_on_its_own() -> None:
    assert resolve(Layer(None, "recommendation"), Layer("1h")) == Settings(
        3600, "theatre", "recommendation", "step"
    )


def test_the_steps_settings_win_over_the_theatres() -> None:
    assert resolve(Layer("10m", "fail"), Layer("1h", "recommendation")) == Settings(
        600, "step", "fail", "step"
    )


def test_the_theatres_on_timeout_applies_to_the_steps_timeout() -> None:
    assert resolve(Layer("10m"), Layer(None, "recommendation")) == Settings(
        600, "step", "recommendation", "theatre"
    )


def test_a_steps_never_is_no_limit_whatever_the_theatre_sets() -> None:
    assert resolve(Layer("never"), Layer("1h", "recommendation")) is None


def test_the_theatres_on_timeout_alone_sets_no_limit() -> None:
    assert resolve(Layer(), Layer(None, "recommendation")) is None


def test_ninety_minutes_and_an_hour_and_a_half_are_the_same_timeout() -> None:
    assert limits.seconds("90m", never=False) == limits.seconds("1h30m", never=False) == 5400


@pytest.mark.parametrize(
    ("given", "never", "problem"),
    [
        ("0s", False, "isn't longer than zero"),
        ("0s", True, "isn't longer than zero"),
        ("soon", True, "isn't a duration"),
        ("10 miles", False, "isn't a duration"),
        ("never", False, "can't be never"),
        (12, True, "isn't a duration"),
    ],
)
def test_a_malformed_timeout_is_refused_without_repeating_it(
    given: object, never: bool, problem: str
) -> None:
    with pytest.raises(limits.Malformed) as refused:
        limits.seconds(given, never=never)
    assert problem in refused.value.problem
    assert ("or never for no limit" in refused.value.valid) is never
    if isinstance(given, str) and given != "never":
        # The problem never repeats it ("0s" is in valid's own "90s" example, which is fine).
        assert given not in refused.value.problem


def test_an_on_timeout_it_doesnt_take_is_refused_naming_both_without_repeating_it() -> None:
    with pytest.raises(limits.Malformed) as refused:
        limits.on_timeout("ignore")
    assert refused.value.valid == "recommendation or fail"
    assert "ignore" not in str(refused.value)


def test_a_limit_recorded_two_days_from_nine_in_sydney() -> None:
    asked = datetime(2026, 12, 5, 9, 0, tzinfo=SYDNEY)
    limit = Limit.starting(Settings(172800, "step", "fail", "default"), asked)
    assert limit.to_data() == {
        "timeout": 172800,
        "timeoutSource": "step",
        "until": "2026-12-07T09:00:00+11:00",
        "onTimeout": "fail",
        "onTimeoutSource": "default",
    }
    assert Limit.read(limit.to_data()) == limit


def test_a_limit_with_no_on_timeout_records_none_and_reads_back() -> None:
    # An ask or wait-for step's limit: its deadline takes the step's timeout exit (step-exits D9).
    asked = datetime(2026, 12, 5, 9, 0, tzinfo=SYDNEY)
    limit = Limit.starting(Settings(172800, "step", None, None), asked)
    assert limit.to_data() == {
        "timeout": 172800,
        "timeoutSource": "step",
        "until": "2026-12-07T09:00:00+11:00",
    }
    assert Limit.read(limit.to_data()) == limit


def test_a_limit_is_overdue_from_its_deadline_on() -> None:
    limit = Limit.starting(
        Settings(60, "theatre", "fail", "default"), datetime(2026, 12, 5, 9, 0, tzinfo=SYDNEY)
    )
    assert not limit.overdue(datetime(2026, 12, 5, 9, 0, 59, tzinfo=SYDNEY))
    assert limit.overdue(datetime(2026, 12, 5, 9, 1, tzinfo=SYDNEY))


def test_a_limit_starts_only_at_an_aware_instant() -> None:
    with pytest.raises(ValueError, match="aware"):
        Limit.starting(Settings(60, "step", "fail", "default"), datetime(2026, 12, 5, 9, 0))


def test_on_timeout_matches_the_actor_and_theatre_schemas_enums_and_no_ask_step_takes_it() -> None:
    flow = json.loads((ROOT / "protocol/schemas/config/flow.schema.json").read_text())
    actor = json.loads((ROOT / "protocol/schemas/config/actor.schema.json").read_text())
    theatre = json.loads((ROOT / "protocol/schemas/config/theatre.schema.json").read_text())
    mid_step = actor["properties"]["questions"]["properties"]["onTimeout"]["enum"]
    questions = theatre["properties"]["questions"]["properties"]["onTimeout"]["enum"]
    assert tuple(mid_step) == tuple(questions) == limits.ON_TIMEOUT
    # An ask step's deadline takes its timeout exit (step-exits design D9).
    assert "onTimeout" not in flow["$defs"]["askStep"]["properties"]


_TIMEOUTS = st.one_of(st.none(), st.sampled_from(["90s", "10m", "1h30m", "2d"]))
_ON_TIMEOUTS = st.one_of(st.none(), st.sampled_from(limits.ON_TIMEOUT))


@settings(max_examples=300, deadline=None)
@given(
    st.one_of(_TIMEOUTS, st.just("never")),
    _ON_TIMEOUTS,
    _TIMEOUTS,
    _ON_TIMEOUTS,
)
def test_a_limit_resolves_exactly_when_a_layer_sets_one_and_takes_the_first_on_timeout_set(
    step_timeout: str | None,
    step_on: str | None,
    theatre_timeout: str | None,
    theatre_on: str | None,
) -> None:
    resolved = resolve(Layer(step_timeout, step_on), Layer(theatre_timeout, theatre_on))
    limited = step_timeout != "never" and (step_timeout or theatre_timeout) is not None
    assert (resolved is not None) is limited
    if resolved is None:
        return
    assert resolved.timeout == limits.seconds(step_timeout or theatre_timeout, never=False)
    assert resolved.timeout_source == ("step" if step_timeout is not None else "theatre")
    assert resolved.on_timeout == (step_on or theatre_on or "fail")
    assert resolved.on_timeout_source == (
        "step" if step_on else "theatre" if theatre_on else "default"
    )


# A recorded question's limit (design D5)

SHIP: dict[str, Any] = {
    "headline": "Ship the writer's change to reviewers?",
    "synopsis": "writer changed the CLI's flags; see the diff.",
    "answer": {"type": "yes-no"},
}
RECOMMENDED: dict[str, Any] = {**SHIP, "recommendation": {"answer": "yes", "rationale": "green"}}
PERFORMANCE = "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f"
ASKED_AT = datetime(2026, 12, 5, 9, 0, tzinfo=SYDNEY)
NOW = values.Recording(ASKED_AT, SYDNEY)


def _asked(question: dict[str, Any], limit: Limit | None) -> record.Question:
    return record.asked(
        question, theatre_to=None, performance=PERFORMANCE, recording=NOW, limit=limit
    )


@pytest.mark.parametrize(
    "limit",
    [
        None,
        Limit.starting(Settings(172800, "step", "recommendation", "theatre"), ASKED_AT),
        Limit.starting(Settings(60, "theatre", "fail", "default"), ASKED_AT),
    ],
)
def test_a_recorded_question_round_trips_its_limit_and_fits_the_schema(
    limit: Limit | None,
) -> None:
    asked = _asked(RECOMMENDED, limit)
    data = asked.to_data()
    assert validator_for(RECORDED).is_valid(data)
    assert ("limit" in data) is (limit is not None)
    assert record.read(data) == asked


def test_a_recorded_limit_with_an_unknown_field_is_refused_by_the_schema() -> None:
    limit = Limit.starting(Settings(60, "step", "fail", "default"), ASKED_AT)
    data = _asked(SHIP, limit).to_data()
    data["limit"]["grace"] = 10
    assert not validator_for(RECORDED).is_valid(data)


def test_recording_a_limit_that_takes_a_recommendation_the_question_hasnt_raises() -> None:
    limit = Limit.starting(Settings(60, "step", "recommendation", "step"), ASKED_AT)
    with pytest.raises(ValueError, match="takes the recommendation"):
        _asked(SHIP, limit)


# A deadline is exact seconds after the ask, across a change of offset (review of #709)


@pytest.mark.parametrize(
    ("zone", "asked", "timeout", "until"),
    [
        # Sydney springs forward at 02:00 on 2026-10-04: 01:30 plus an hour is 03:30.
        ("Australia/Sydney", datetime(2026, 10, 4, 1, 30), 3600, "2026-10-04T03:30:00+11:00"),
        # London falls back at 02:00 on 2026-10-25: 00:30 plus two hours is 01:30, an hour on.
        ("Europe/London", datetime(2026, 10, 25, 0, 30), 7200, "2026-10-25T01:30:00+00:00"),
        # Two days across Sydney's change is 48 real hours, not 47.
        ("Australia/Sydney", datetime(2026, 10, 3, 9, 0), 172800, "2026-10-05T10:00:00+11:00"),
    ],
)
def test_a_deadline_across_a_change_of_offset_is_exact_seconds_later(
    zone: str, asked: datetime, timeout: int, until: str
) -> None:
    at = asked.replace(tzinfo=zoneinfo.ZoneInfo(zone))
    limit = Limit.starting(Settings(timeout, "step", "fail", "default"), at)
    assert limit.to_data()["until"] == until
    assert limit.until.astimezone(UTC) - at.astimezone(UTC) == timedelta(seconds=timeout)


@given(
    asked=st.datetimes(
        min_value=datetime(2026, 1, 1), max_value=datetime(2027, 12, 31), timezones=st.just(UTC)
    ),
    timeout=st.integers(1, 30 * 86400),
    zone=st.sampled_from(["Australia/Sydney", "Europe/London", "America/New_York", "UTC"]),
)
@settings(max_examples=200)
def test_every_deadline_is_its_timeout_after_the_ask_in_real_time(
    asked: datetime, timeout: int, zone: str
) -> None:
    at = asked.replace(microsecond=0).astimezone(zoneinfo.ZoneInfo(zone))
    limit = Limit.starting(Settings(timeout, "step", "fail", "default"), at)
    assert limit.until.astimezone(UTC) - at.astimezone(UTC) == timedelta(seconds=timeout)
    # Read back with its fixed offset, it's the same instant. Compared in UTC: in a repeated
    # hour, == between a zone's time and a fixed offset's is False even for one instant (PEP 495).
    assert Limit.read(limit.to_data()).until.astimezone(UTC) == limit.until.astimezone(UTC)


def test_overdue_compares_instants_not_the_wall_clock_in_one_zone() -> None:
    # London falls back at 02:00 on 2026-10-25, so 01:00 to 02:00 happens twice. Asked at 00:30
    # BST with two hours, the deadline is the second 01:30 (GMT). At the first 01:45 (BST), 45
    # minutes before it, the wall clock reads later than the deadline, but it hasn't passed.
    london = zoneinfo.ZoneInfo("Europe/London")
    asked = datetime(2026, 10, 25, 0, 30, tzinfo=london)
    limit = Limit.starting(Settings(7200, "step", "fail", "default"), asked)
    assert limit.to_data()["until"] == "2026-10-25T01:30:00+00:00"
    assert not limit.overdue(datetime(2026, 10, 25, 1, 45, fold=0, tzinfo=london))
    assert limit.overdue(datetime(2026, 10, 25, 1, 30, fold=1, tzinfo=london))


# An agent's question: the actor's layer between the call and the theatre (mid-step-ask design D6)


def test_the_actors_timeout_wins_over_the_theatres_and_the_theatres_on_timeout_fills_in() -> None:
    assert resolve(Layer(), Layer("1h", "recommendation"), actor=Layer("2d")) == Settings(
        172800, "actor", "recommendation", "theatre"
    )


def test_the_actors_on_timeout_wins_over_the_theatres() -> None:
    assert resolve(Layer(), Layer("1h", "recommendation"), actor=Layer(None, "fail")) == Settings(
        3600, "theatre", "fail", "actor"
    )


def test_an_actors_never_is_no_limit_whatever_the_theatre_sets() -> None:
    assert resolve(Layer(), Layer("1h", "recommendation"), actor=Layer("never")) is None


@settings(max_examples=300, deadline=None)
@given(
    st.one_of(_TIMEOUTS, st.just("never")),
    _ON_TIMEOUTS,
    _TIMEOUTS,
    _ON_TIMEOUTS,
)
def test_an_agents_limit_resolves_as_a_steps_does_with_the_actor_in_the_steps_place(
    actor_timeout: str | None,
    actor_on: str | None,
    theatre_timeout: str | None,
    theatre_on: str | None,
) -> None:
    theatre = Layer(theatre_timeout, theatre_on)
    as_actor = resolve(Layer(), theatre, actor=Layer(actor_timeout, actor_on))
    as_step = resolve(Layer(actor_timeout, actor_on), theatre)
    if as_step is None:
        assert as_actor is None
        return
    renamed = {"step": "actor"}
    assert as_actor == Settings(
        as_step.timeout,
        "actor" if as_step.timeout_source == "step" else as_step.timeout_source,
        as_step.on_timeout,
        renamed.get(as_step.on_timeout_source, as_step.on_timeout_source),  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    ("given_to", "asker", "theatre_to", "source"),
    [
        ("director", None, "director", "step"),
        ("director", record.Asker("writer", "director"), "director", "call"),
        (None, record.Asker("writer", "director"), "director", "actor"),
        (None, record.Asker("writer"), "director", "theatre"),
        (None, record.Asker("writer"), None, "default"),
        (None, None, None, "default"),
    ],
    ids=["a step's", "a call's", "the actor's", "the theatre's", "an agent's default", "default"],
)
def test_the_role_and_its_source_come_from_the_nearest_layer(
    given_to: str | None, asker: record.Asker | None, theatre_to: str | None, source: str
) -> None:
    question = {**RECOMMENDED, **({"to": given_to} if given_to else {})}
    asked = record.asked(
        question, theatre_to=theatre_to, performance=PERFORMANCE, recording=NOW, asker=asker
    )
    assert (asked.to, asked.to_source) == ("director", source)
    data = asked.to_data()
    assert validator_for(RECORDED).is_valid(data)
    assert record.read(data) == asked


def test_an_agents_limit_round_trips_with_the_actor_as_its_source() -> None:
    limit = Limit.starting(Settings(3600, "actor", "recommendation", "actor"), ASKED_AT)
    asked = record.asked(
        RECOMMENDED,
        theatre_to=None,
        performance=PERFORMANCE,
        recording=NOW,
        limit=limit,
        asker=record.Asker("writer"),
    )
    data = asked.to_data()
    assert validator_for(RECORDED).is_valid(data)
    assert record.read(data) == asked
