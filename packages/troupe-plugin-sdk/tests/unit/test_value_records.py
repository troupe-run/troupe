"""Recorded typed values: written in their canonical form, checked against the schema, and read
back equal (spec: value-types, "A recorded value reads back as it was written", "The schema
defines declarations and recorded values"; value-types design D2)."""

from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sdk_values import labels, value_validator
from troupe_plugin_sdk.values import (
    ChoiceValue,
    DateTimeValue,
    DateValue,
    DurationValue,
    NumberValue,
    TextValue,
    TimeValue,
    Value,
    ValueRefused,
    YesNoValue,
    ZoneValue,
    read_value,
)

_offsets = st.integers(-14 * 60, 14 * 60).map(lambda m: timezone(timedelta(minutes=m)))

values: st.SearchStrategy[Value] = st.one_of(
    st.text().filter(lambda t: bool(t.strip())).map(TextValue),
    st.decimals(-(10**9), 10**9, places=4, allow_nan=False)
    .map(lambda d: Decimal(repr(float(d))))
    .map(NumberValue),
    st.integers(0, 10**9).map(DurationValue),
    st.dates().map(DateValue),
    st.builds(
        TimeValue,
        st.times().map(lambda t: t.replace(microsecond=0)),
        st.sampled_from(["Australia/Sydney", "UTC", "Europe/London"]),
    ),
    st.builds(
        lambda moment, offset: DateTimeValue(moment.replace(microsecond=0, tzinfo=offset)),
        st.datetimes(min_value=datetime(2, 1, 1), max_value=datetime(9998, 1, 1)),
        _offsets,
    ),
    st.sampled_from(["Australia/Sydney", "UTC", "Europe/London"]).map(ZoneValue),
    st.sampled_from(["yes", "no"]).map(YesNoValue),  # type: ignore[arg-type]
    st.lists(labels, min_size=1, max_size=4, unique=True).map(
        lambda chosen: ChoiceValue(chosen=tuple(chosen))
    ),
    st.text().filter(lambda t: bool(t.strip())).map(lambda text: ChoiceValue(other=text)),
)


@given(values)
def test_every_value_the_sdk_writes_validates_and_reads_back_equal(value: Value) -> None:
    data = value.to_data()
    value_validator().validate(data)
    assert read_value(data, field="v") == value


@pytest.mark.parametrize(
    ("value", "data"),
    [
        (TextValue("Keep"), {"type": "text", "value": "Keep"}),
        (NumberValue(Decimal("12.50")), {"type": "number", "value": 12.5}),
        (NumberValue(Decimal(12)), {"type": "number", "value": 12}),
        (DurationValue(5400), {"type": "duration", "value": 5400}),
        (DateValue(date(2026, 12, 24)), {"type": "date", "value": "2026-12-24"}),
        (
            TimeValue(time(12), "Australia/Sydney"),
            {"type": "time", "value": "12:00:00", "zone": "Australia/Sydney"},
        ),
        (
            DateTimeValue(datetime(2026, 12, 24, 9, tzinfo=timezone(timedelta(hours=11)))),
            {"type": "datetime", "value": "2026-12-24T09:00:00+11:00"},
        ),
        (ZoneValue("Europe/London"), {"type": "zone", "value": "Europe/London"}),
        (YesNoValue("yes"), {"type": "yes-no", "value": "yes"}),
        (ChoiceValue(chosen=("Keep",)), {"type": "choice", "value": ["Keep"]}),
        (ChoiceValue(other="Keep both"), {"type": "choice", "other": "Keep both"}),
    ],
)
def test_each_type_is_recorded_tagged_with_its_type_in_its_canonical_form(
    value: Value, data: dict[str, Any]
) -> None:
    assert value.to_data() == data


def test_equal_instants_at_different_offsets_are_equal_values() -> None:
    sydney = read_value({"type": "datetime", "value": "2026-12-24T09:00:00+11:00"}, field="v")
    utc = read_value({"type": "datetime", "value": "2026-12-23T22:00:00+00:00"}, field="v")
    assert sydney == utc


def test_a_naive_datetime_value_cant_be_made() -> None:
    with pytest.raises(ValueError, match="aware"):
        DateTimeValue(datetime(2026, 12, 24, 9))


@pytest.mark.parametrize(
    ("data", "where"),
    [
        ({"type": "duration", "value": 1.5}, "v.value"),
        ({"type": "duration", "value": -1}, "v.value"),
        ({"type": "duration", "value": 2**53}, "v.value"),
        ({"type": "duration", "value": "1h30m"}, "v.value"),
        ({"type": "boolean", "value": True}, "v.type"),
        ({"value": "x"}, "v.type"),
        ({"type": "choice", "value": ["A"], "other": "B"}, "v"),
        ({"type": "choice"}, "v"),
        ({"type": "choice", "value": []}, "v.value"),
        ({"type": "choice", "value": ["A", "A"]}, "v.value"),
        ({"type": "choice", "value": [" A"]}, "v.value[0]"),
        ({"type": "text", "value": " "}, "v.value"),
        ({"type": "text"}, "v.value"),
        ({"type": "text", "value": "x", "zone": "UTC"}, "v.zone"),
        ({"type": "number", "value": True}, "v.value"),
        ({"type": "number", "value": "12"}, "v.value"),
        ({"type": "time", "value": "12:00", "zone": "UTC"}, "v.value"),
        ({"type": "time", "value": "12:00:00"}, "v.zone"),
        ({"type": "datetime", "value": "2026-12-24T09:00:00Z"}, "v.value"),
        ({"type": "datetime", "value": "2026-12-24T09:00+11:00"}, "v.value"),
        ({"type": "yes-no", "value": True}, "v.value"),
        ({"type": "zone", "value": "Europe/../London"}, "v.value"),
        ({"type": "zone"}, "v.value"),
        ({"type": "zone", "value": "UTC", "min": "UTC"}, "v.min"),
    ],
)
def test_a_recorded_value_the_schema_refuses_is_refused_naming_where(
    data: dict[str, Any], where: str
) -> None:
    with pytest.raises(ValueRefused) as caught:
        read_value(data, field="v")
    assert caught.value.field == where
    assert not value_validator().is_valid(data)


@pytest.mark.parametrize("number", [2**53, -(2**53), 10**400, 1e300])
def test_a_recorded_number_a_json_number_cant_hold_exactly_is_refused(number: float) -> None:
    with pytest.raises(ValueRefused) as caught:
        read_value({"type": "number", "value": number}, field="v")
    assert (caught.value.field, caught.value.problem) == ("v.value", "can't be recorded exactly")


@pytest.mark.parametrize(
    "data",
    [
        {"type": "date", "value": "2026-02-30"},
        {"type": "datetime", "value": "2026-02-30T09:00:00+11:00"},
    ],
)
def test_a_recorded_date_that_doesnt_exist_is_refused_though_the_schemas_pattern_accepts_it(
    data: dict[str, Any],
) -> None:
    with pytest.raises(ValueRefused) as caught:
        read_value(data, field="v")
    assert caught.value.field == "v.value"
    assert value_validator().is_valid(data)


def test_a_recorded_datetime_reads_back_at_its_offset() -> None:
    value = read_value({"type": "datetime", "value": "2026-12-24T09:00:00-05:30"}, field="v")
    assert isinstance(value, DateTimeValue)
    assert value.value.utcoffset() == -timedelta(hours=5, minutes=30)
    assert value.value.astimezone(UTC).hour == 14


@pytest.mark.parametrize(
    "data",
    [
        {"type": "time", "value": "12:00:00\n", "zone": "UTC"},
        {"type": "time", "value": "12:00:00", "zone": "UTC\n"},
        {"type": "datetime", "value": "2026-12-24T09:00:00+11:00\n"},
        {"type": "date", "value": "2026-12-24\n"},
        {"type": "choice", "value": ["Keep\n"]},
    ],
)
def test_a_recorded_value_with_a_trailing_newline_is_refused(data: dict[str, Any]) -> None:
    with pytest.raises(ValueRefused):
        read_value(data, field="v")
