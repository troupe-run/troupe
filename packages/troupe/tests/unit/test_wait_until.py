"""wait-until's time rules: the instant a time of day or a timestamp names, worked out from the
clock and zone as data (spec: tools, wait-until's requirements; wait-until design D4, D5)."""

from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from troupe.core import tools
from troupe.core.tools import cues, running
from troupe.core.tools.wait_until import due
from troupe_plugin_sdk import values

SYDNEY = ZoneInfo("Australia/Sydney")
LONDON = ZoneInfo("Europe/London")
AEDT = timezone(timedelta(hours=11))


def _at(
    zone: ZoneInfo, year: int, month: int, day: int, hour: int, minute: int = 0, second: int = 0
) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=zone)


def _time(text: str, zone: str = "Australia/Sydney") -> dict[str, values.Value]:
    hours, minutes = (int(part) for part in text.split(":"))
    return {"until": values.TimeValue(time(hours, minutes), zone)}


def _stamp(moment: datetime) -> dict[str, values.Value]:
    return {"until": values.DateTimeValue(moment)}


def _no_zone() -> ZoneInfo:
    raise AssertionError("wait-until reads its zone from its inputs, never the machine's")


def _start(
    inputs: Mapping[str, tools.Recorded], now: datetime
) -> cues.Done | cues.Pause | cues.Failed:
    context = cues.ToolContext(now, _no_zone, None, "0193b0a2-7c3e-7b1a-9d2f-3a4b5c6d7e8f")
    return running.start("wait-until", inputs, context)


def _paused_until(inputs: Mapping[str, tools.Recorded], now: datetime) -> str:
    started = _start(inputs, now)
    assert isinstance(started, cues.Pause)
    assert isinstance(started.cue, cues.TimeCue)
    return started.cue.until.isoformat()


# Requirement: wait-until waits until a time of day or a timestamp


def test_a_timestamp_ahead_pauses_until_it() -> None:
    until = datetime(2026, 12, 12, 9, tzinfo=AEDT)
    assert _paused_until(_stamp(until), _at(SYDNEY, 2026, 12, 5, 10)) == "2026-12-12T09:00:00+11:00"


# Requirement: A time of day is read in the step's zone, or the recording machine's


def test_a_time_of_day_still_to_come_today_pauses_until_today() -> None:
    assert _paused_until(_time("09:00"), _at(SYDNEY, 2026, 12, 6, 8)) == "2026-12-06T09:00:00+11:00"


def test_a_time_of_day_in_a_named_zone_is_that_zones_time() -> None:
    # 08:00 on 6 December in Sydney is 21:00 on 5 December in London, past 09:00 there.
    inputs = _time("09:00", "Europe/London")
    assert _paused_until(inputs, _at(SYDNEY, 2026, 12, 6, 8)) == "2026-12-06T09:00:00+00:00"


def test_a_time_of_day_holds_as_an_instant_wherever_its_clock_is_read() -> None:
    # The same moment, read from a London clock: the pause is the same instant.
    sydney = _start(_time("09:00"), _at(SYDNEY, 2026, 12, 6, 10))
    london = _start(_time("09:00"), _at(SYDNEY, 2026, 12, 6, 10).astimezone(LONDON))
    assert isinstance(sydney, cues.Pause)
    assert isinstance(london, cues.Pause)
    assert isinstance(sydney.cue, cues.TimeCue)
    assert isinstance(london.cue, cues.TimeCue)
    assert sydney.cue.until == london.cue.until


# Requirement: A time of day already passed today means the next one


def test_a_time_of_day_passed_today_pauses_until_tomorrows() -> None:
    assert (
        _paused_until(_time("09:00"), _at(SYDNEY, 2026, 12, 6, 10)) == "2026-12-07T09:00:00+11:00"
    )


def test_a_time_of_day_reached_exactly_is_done_at_once() -> None:
    now = _at(SYDNEY, 2026, 12, 6, 9)
    started = _start(_time("09:00"), now)
    assert isinstance(started, cues.Done)
    assert started.output["due"] == values.DateTimeValue(now)
    assert started.output["resumed"] == values.DateTimeValue(now)


def test_a_time_of_day_a_second_past_waits_a_day_less_a_second() -> None:
    now = _at(SYDNEY, 2026, 12, 6, 9, 0, 1)
    assert _paused_until(_time("09:00"), now) == "2026-12-07T09:00:00+11:00"


@given(
    st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1)),
    st.times().map(lambda t: t.replace(second=0, microsecond=0)),
    st.sampled_from(["Australia/Sydney", "Europe/London", "America/New_York", "Asia/Kolkata"]),
)
def test_a_time_of_day_is_due_within_a_day_and_at_or_after_now(
    naive: datetime, at: time, zone: str
) -> None:
    now = naive.replace(microsecond=0, tzinfo=UTC)
    when = due(values.TimeValue(at, zone), now)
    assert now <= when <= now + timedelta(days=1, hours=1)
    local = when.astimezone(ZoneInfo(zone))
    # On the time, or moved forward past a gap the clocks skipped on that day.
    assert local.time() == at or _skipped(local.date(), at, ZoneInfo(zone))


def _skipped(day: date, at: time, zone: ZoneInfo) -> bool:
    """Whether ``zone``'s clocks skip ``at`` on ``day`` (or the day before, for a gap whose
    resolved time lands after midnight)."""
    for candidate in (day, day - timedelta(days=1)):
        naive = datetime.combine(candidate, at)
        back = naive.replace(tzinfo=zone).astimezone(UTC).astimezone(zone).replace(tzinfo=None)
        if back != naive:
            return True
    return False


# Requirement: A time of day in a clock change is resolved as RFC 5545 does


def test_a_time_of_day_the_clocks_skip_is_due_after_the_gap() -> None:
    now = _at(SYDNEY, 2026, 10, 4, 1)
    assert _paused_until(_time("02:30"), now) == "2026-10-04T03:30:00+11:00"


def test_a_time_of_day_that_happens_twice_is_due_at_the_first() -> None:
    now = _at(SYDNEY, 2026, 4, 5, 1)
    assert _paused_until(_time("02:30"), now) == "2026-04-05T02:30:00+11:00"


# Requirement: A timestamp already past carries on straight away


def test_a_past_timestamp_is_done_at_once_with_its_due_before_it_resumed() -> None:
    until = datetime(2026, 12, 1, 9, tzinfo=UTC)
    now = _at(SYDNEY, 2026, 12, 5, 10)
    started = _start(_stamp(until), now)
    assert isinstance(started, cues.Done)
    assert started.output["due"] == values.DateTimeValue(until)
    assert started.output["resumed"] == values.DateTimeValue(now)
    assert started.output["early"] == values.YesNoValue("no")


def test_a_timestamp_equal_to_now_is_done_at_once() -> None:
    now = _at(SYDNEY, 2026, 12, 5, 10)
    assert isinstance(_start(_stamp(now), now), cues.Done)


# Requirement: wait-until's output says what it waited for and when it carried on


def test_a_wait_until_carried_on_when_due_says_until_due_resumed_and_not_early() -> None:
    inputs = _time("09:00")
    cue = cues.TimeCue(datetime(2026, 12, 7, 9, tzinfo=AEDT))
    output = running.resume("wait-until", inputs, cue, _at(SYDNEY, 2026, 12, 7, 9, 5), early=False)
    assert running.output_data(output) == {
        "until": {"type": "time", "value": "09:00:00", "zone": "Australia/Sydney"},
        "due": {"type": "datetime", "value": "2026-12-07T09:00:00+11:00"},
        "resumed": values.DateTimeValue(_at(SYDNEY, 2026, 12, 7, 9, 5).astimezone()).to_data(),
        "early": {"type": "yes-no", "value": "no"},
    }


def test_a_wait_until_cut_short_is_early() -> None:
    cue = cues.TimeCue(datetime(2026, 12, 7, 9, tzinfo=AEDT))
    at = _at(SYDNEY, 2026, 12, 7, 8, 30)
    output = running.resume("wait-until", _time("09:00"), cue, at, early=True)
    assert output["due"] == values.DateTimeValue(cue.until)
    assert output["resumed"] == values.DateTimeValue(at)
    assert output["early"] == values.YesNoValue("yes")


def test_a_wait_until_resumed_with_now_once_due_is_not_early() -> None:
    cue = cues.TimeCue(datetime(2026, 12, 7, 9, tzinfo=AEDT))
    output = running.resume("wait-until", _time("09:00"), cue, cue.until, early=True)
    assert output["early"] == values.YesNoValue("no")


# Requirement: A timestamp without an offset is read in the step's zone


NOW = _at(SYDNEY, 2026, 12, 6, 8)


def _read(given: dict[str, str], machine: ZoneInfo = SYDNEY) -> dict[str, tools.Recorded]:
    return tools.inputs("wait-until", given, NOW, lambda: machine)


def _never() -> ZoneInfo:
    raise AssertionError("the machine's zone was asked for")


def test_a_local_timestamp_in_a_named_zone_is_read_in_that_zone() -> None:
    given = {"until": "2026-12-12T09:00", "zone": "Europe/London"}
    parsed = _read(given)
    assert parsed["until"] == values.DateTimeValue(datetime(2026, 12, 12, 9, tzinfo=UTC))
    assert parsed["zone"] == values.ZoneValue("Europe/London")
    assert _paused_until(parsed, _at(SYDNEY, 2026, 12, 6, 8)) == "2026-12-12T09:00:00+00:00"


def test_a_local_timestamp_without_a_zone_is_read_in_the_machines() -> None:
    parsed = _read({"until": "2026-12-12T09:00"})
    assert parsed["until"] == values.DateTimeValue(datetime(2026, 12, 12, 9, tzinfo=AEDT))


def test_a_time_of_day_takes_the_steps_zone_over_the_machines() -> None:
    parsed = tools.inputs("wait-until", {"until": "09:00", "zone": "Europe/London"}, NOW, _never)
    assert parsed["until"] == values.TimeValue(time(9), "Europe/London")


def test_a_time_of_day_without_a_zone_takes_the_machines() -> None:
    parsed = _read({"until": "09:00"}, LONDON)
    assert parsed["until"] == values.TimeValue(time(9), "Europe/London")


def test_an_offset_timestamp_keeps_its_offset_whatever_the_machines_zone() -> None:
    parsed = _read({"until": "2026-12-12T09:00+05:30"}, LONDON)
    assert parsed["until"] == values.DateTimeValue(
        datetime(2026, 12, 12, 9, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    )


@pytest.mark.parametrize("until", ["2026-12-12T09:00+05:30", "2026-12-12T09:00Z"])
def test_an_offset_timestamp_never_asks_for_the_machines_zone(until: str) -> None:
    # An offset already fixes the instant (wait-until design D8; #682 review).
    parsed = tools.inputs("wait-until", {"until": until}, NOW, _never)
    assert isinstance(parsed["until"], values.DateTimeValue)
